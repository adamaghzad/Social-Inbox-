import time
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select, delete
import pyotp
from ..db import get_db
from ..models import User, Membership, AuthSession
from ..security import (current, verify_password, new_session, throttle, audit, encrypt, decrypt, passwords)
from .schemas import Login, Code

router = APIRouter(prefix="/auth", tags=["authentication"])
DUMMY_HASH = passwords.hash("not-a-valid-password")


@router.post("/login")
def login(data: Login, request: Request, response: Response, db=Depends(get_db, scope="function")):
    from ..config import settings
    origin = request.headers.get("origin")
    if origin and origin.rstrip("/") != settings().public_url.rstrip("/"):
        raise HTTPException(403, "Origine interdite")
    throttle(db, "login-ip:" + (request.client.host if request.client else "unknown"), limit=30)
    throttle(db, "login-user:" + data.email.strip().casefold(), limit=10)
    user = db.scalar(select(User).where(User.email == data.email.strip().casefold()).with_for_update())
    valid = verify_password(user.password_hash if user else DUMMY_HASH, data.password)
    if not user or not valid or not user.active:
        raise HTTPException(401, "Identifiants incorrects")
    if user.totp_enabled:
        step = int(time.time()) // 30
        if not data.totp or step <= user.totp_last_step or not pyotp.TOTP(decrypt(user.totp_secret)).verify(data.totp, valid_window=0):
            raise HTTPException(401, "Code TOTP requis ou invalide")
        user.totp_last_step = step
    members = list(db.scalars(select(Membership).where(Membership.user_id == user.id, Membership.active.is_(True))))
    if len(members) != 1:
        raise HTTPException(403, "Accès indisponible : une seule organisation active par compte est requise")
    new_session(db, user, members[0], response, data.remember)
    audit(db, members[0].org_id, user.id, "auth.login", user.id)
    return {"ok": True, "user": {"id": user.id, "name": user.name, "role": members[0].role}}


@router.get("/me")
def me(p=Depends(current)):
    return {"id": p.user.id, "email": p.user.email, "name": p.user.name, "role": p.role, "org_id": p.org_id, "totp_enabled": p.user.totp_enabled}


@router.post("/logout")
def logout(response: Response, p=Depends(current), db=Depends(get_db, scope="function")):
    db.delete(p.session)
    response.delete_cookie("si_session", path="/")
    response.delete_cookie("si_csrf", path="/")
    audit(db, p.org_id, p.user.id, "auth.logout", p.user.id)
    return {"ok": True}


@router.post("/totp/setup")
def totp_setup(p=Depends(current), db=Depends(get_db, scope="function")):
    if p.user.totp_enabled:
        raise HTTPException(409, "TOTP déjà activé")
    secret = pyotp.random_base32()
    p.user.totp_secret = encrypt(secret)
    return {"secret": secret, "uri": pyotp.TOTP(secret).provisioning_uri(p.user.email, issuer_name="Social Inbox")}


@router.post("/totp/confirm")
def totp_confirm(data: Code, p=Depends(current), db=Depends(get_db, scope="function")):
    throttle(db, "totp:" + p.user.id, limit=5, seconds=60)
    if not p.user.totp_secret or not pyotp.TOTP(decrypt(p.user.totp_secret)).verify(data.code):
        raise HTTPException(422, "Code invalide")
    p.user.totp_enabled = True
    p.user.totp_last_step = int(time.time()) // 30
    db.execute(delete(AuthSession).where(AuthSession.user_id == p.user.id, AuthSession.id != p.session.id))
    audit(db, p.org_id, p.user.id, "auth.totp_enabled", p.user.id)
    return {"ok": True}
