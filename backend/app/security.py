import base64
import hashlib
import hmac
import json
import secrets
from datetime import timedelta
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from cryptography.fernet import Fernet
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select, case
from .config import settings
from .db import get_db
from .models import (AuthSession, Membership, User, AuditLog, Event, RateLimit, now, utc)

passwords = PasswordHasher()
ROLES = {"reader": 0, "agent": 1, "senior": 2, "admin": 3}


def digest(value: str):
    return hashlib.sha256(value.encode()).hexdigest()


def cipher():
    key = hashlib.sha256(settings().secret_key.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt(value):
    return cipher().encrypt(json.dumps(value).encode()).decode()


def decrypt(value):
    return json.loads(cipher().decrypt(value.encode()))


def verify_password(encoded, plain):
    try:
        return passwords.verify(encoded, plain)
    except (VerificationError, InvalidHashError):
        return False


def audit(db, org_id, actor, action, resource, **details):
    # Callers supply IDs, versions and state only: never message text, email or credentials.
    db.add(AuditLog(org_id=org_id, actor_id=actor, action=action, resource_id=resource, details=details))
    db.add(Event(org_id=org_id, kind=action, resource_id=resource))
    if action in {"risk.alert", "sla.breached"}:
        from .services.notifications import queue_alert
        queue_alert(db, org_id, action, resource)


def throttle(db, key, limit=10, seconds=300, amount=1):
    """Persist an atomic counter without committing the caller's business transaction."""
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from sqlalchemy.dialects.sqlite import insert as sqlite_insert
    key = digest(key)
    timestamp = now()
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    statement = insert(RateLimit).values(key=key, count=amount, reset_at=timestamp+timedelta(seconds=seconds))
    statement = statement.on_conflict_do_update(index_elements=[RateLimit.key], set_={
        "count": case((RateLimit.reset_at <= timestamp, amount), else_=RateLimit.count+amount),
        "reset_at": case((RateLimit.reset_at <= timestamp, timestamp+timedelta(seconds=seconds)), else_=RateLimit.reset_at),
    }).returning(RateLimit.count)
    with db.get_bind().begin() as connection:
        count = connection.scalar(statement)
    if count > limit:
        raise HTTPException(429, "Trop de tentatives. Réessayez plus tard.")


class Principal:
    def __init__(self, user, membership, session):
        self.user, self.membership, self.session = user, membership, session
        self.org_id = membership.org_id
        self.role = membership.role


def current(request: Request, db=Depends(get_db, scope="function")):
    token = request.cookies.get("si_session", "")
    session = db.scalar(select(AuthSession).where(AuthSession.token_hash == digest(token))) if token else None
    if not session or utc(session.expires_at) <= now():
        raise HTTPException(401, "Session expirée")
    user = db.get(User, session.user_id)
    member = db.scalar(select(Membership).where(Membership.user_id == session.user_id,
                                               Membership.org_id == session.org_id, Membership.active.is_(True)))
    if not user or not user.active or not member:
        raise HTTPException(401, "Session révoquée")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        csrf = request.headers.get("x-csrf-token", "")
        if not csrf or not hmac.compare_digest(session.csrf_hash, digest(csrf)):
            raise HTTPException(403, "Jeton CSRF invalide")
        origin = request.headers.get("origin")
        if origin and origin.rstrip("/") != settings().public_url.rstrip("/"):
            raise HTTPException(403, "Origine interdite")
    return Principal(user, member, session)


def require(role):
    def dependency(principal=Depends(current)):
        if ROLES.get(principal.role, -1) < ROLES[role]:
            raise HTTPException(403, "Droits insuffisants")
        return principal
    return dependency


def scoped(db, model, identity, org_id, lock=False):
    query = select(model).where(model.id == identity, model.org_id == org_id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    row = db.scalar(query)
    if not row:
        raise HTTPException(404, "Ressource introuvable")
    return row


def new_session(db, user, member, response, remember=False):
    token, csrf = secrets.token_urlsafe(40), secrets.token_urlsafe(32)
    db.add(AuthSession(org_id=member.org_id, user_id=user.id, token_hash=digest(token),
                       csrf_hash=digest(csrf), expires_at=now() + timedelta(hours=settings().session_hours if remember else 1)))
    options = dict(secure=settings().cookie_secure, samesite="strict", path="/")
    if remember:
        options["max_age"] = settings().session_hours * 3600
    response.set_cookie("si_session", token, httponly=True, **options)
    response.set_cookie("si_csrf", csrf, httponly=False, **options)
