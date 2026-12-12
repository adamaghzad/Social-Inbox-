import json
import hmac
from collections import Counter
from fastapi import APIRouter, Depends, HTTPException, Request, Query, Path
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from ..db import get_db
from ..models import Account, Job
from ..security import decrypt, throttle
from ..config import settings
from ..providers.channels import verify_webhook, verify_meta_signature, telegram_messages, meta_messages, decode64
from ..services.processing import ingest, delivery_receipts

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


def account_for(db, identity):
    account = db.scalar(select(Account).where(Account.id == identity, Account.enabled.is_(True)))
    if not account:
        raise HTTPException(404)
    return account


async def event_body(request):
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > 1024*1024:
            raise HTTPException(413, "Événement trop volumineux")
    return bytes(body)


def dispatch_batches(db, batches, payload):
    if sum(len(incoming) for _, incoming in batches) > 100:
        raise HTTPException(413, "Trop de messages par événement")
    # All counters are reserved before any tenant's message/job/receipt mutations.
    for account, incoming in batches:
        for sender, amount in Counter(message.sender for message in incoming).items():
            throttle(db, "sender:" + account.id + ":" + sender, limit=120, seconds=60, amount=amount)
    count = 0
    for account, incoming in batches:
        for message in incoming:
            _, created = ingest(db, account, message)
            count += created
        if account.channel in {"whatsapp", "facebook"}:
            delivery_receipts(db, account, payload)
    return {"accepted": True, "created": count}


def registered_app(app_id):
    value = settings().meta_webhook_apps.get(app_id)
    if not value:
        raise HTTPException(404)
    if not value.get("app_secret") or not value.get("verify_token"):
        raise HTTPException(503, "Configuration du webhook partagé incomplète")
    return value


@router.get("/meta/{app_id}", response_class=PlainTextResponse)
def verify_shared(app_id: str = Path(pattern=r"^\d{1,64}$"), mode: str = Query(alias="hub.mode"),
                  token: str = Query(alias="hub.verify_token", max_length=1000),
                  challenge: str = Query(alias="hub.challenge", max_length=200)):
    value = registered_app(app_id)
    if mode != "subscribe" or not hmac.compare_digest(token.encode(), value["verify_token"].encode()):
        raise HTTPException(403, "Vérification refusée")
    return challenge


@router.post("/meta/{app_id}")
async def shared_meta(request: Request, app_id: str = Path(pattern=r"^\d{1,64}$"), db=Depends(get_db, scope="function")):
    value = registered_app(app_id)
    body = await event_body(request)
    if not verify_meta_signature(value["app_secret"], request.headers, body):
        raise HTTPException(403, "Signature invalide")
    try:
        payload = json.loads(body)
        if payload.get("object") == "page":
            channel = "facebook"
            identities = {str(entry["id"]) for entry in payload.get("entry", [])}
        elif payload.get("object") == "whatsapp_business_account":
            channel = "whatsapp"
            identities = {str(change["value"]["metadata"]["phone_number_id"]) for entry in payload.get("entry", [])
                          for change in entry.get("changes", []) if "metadata" in change.get("value", {})}
        else:
            raise ValueError("unsupported Meta object")
        if len(identities) > 100:
            raise HTTPException(413, "Trop de comptes par événement")
        candidates = list(db.scalars(select(Account).where(Account.channel == channel, Account.enabled.is_(True), Account.external_id.in_(identities))
                                    .order_by(Account.id).with_for_update().execution_options(populate_existing=True)))
        batches, routed = [], set()
        verified = {account.external_id for account in candidates if account.identity_verified and str(account.config.get("app_id", "")) == app_id}
        for account in sorted(candidates, key=lambda row: row.id):
            if str(account.config.get("app_id", "")) != app_id:
                continue
            if not account.identity_verified:
                # An unverified tenant cannot reserve or interrupt a verified Page's callback.
                if account.external_id not in verified and verify_webhook(account, request.headers, body):
                    raise HTTPException(503, "Compte Meta en attente de vérification")
                continue
            if not verify_webhook(account, request.headers, body) or account.external_id in routed:
                # Retry rather than acknowledge/drop data until the operator fixes the binding.
                raise HTTPException(503, "Compte Meta non vérifié ou configuration incompatible")
            routed.add(account.external_id)
            batches.append((account, meta_messages(channel, payload, account.external_id)))
        return dispatch_batches(db, batches, payload)
    except (AttributeError, KeyError, ValueError, TypeError) as exc:
        raise HTTPException(422, "Événement invalide") from exc


@router.get("/{account_id}", response_class=PlainTextResponse)
def verify(account_id: str, mode: str = Query(alias="hub.mode"), token: str = Query(alias="hub.verify_token"),
           challenge: str = Query(alias="hub.challenge", max_length=200), db=Depends(get_db, scope="function")):
    account = account_for(db, account_id)
    expected = decrypt(account.credentials).get("verify_token", "")
    if account.channel not in {"facebook", "whatsapp"} or mode != "subscribe" or not expected or not hmac.compare_digest(token.encode(), expected.encode()):
        raise HTTPException(403, "Vérification refusée")
    return challenge


@router.post("/{account_id}", status_code=200)
async def webhook(account_id: str, request: Request, db=Depends(get_db, scope="function")):
    account = account_for(db, account_id)
    body = await event_body(request)
    if not verify_webhook(account, request.headers, body):
        raise HTTPException(403, "Signature invalide")
    try:
        payload = json.loads(body)
        if not isinstance(payload, dict):
            raise ValueError("object required")
        if account.channel == "email":
            notification = json.loads(decode64(payload["message"]["data"]))
            if notification["emailAddress"].casefold() != account.external_id.casefold():
                raise HTTPException(403, "Boîte incompatible")
            db.add(Job(org_id=account.org_id, kind="gmail_sync", params={"account_id": account.id}))
            count = 0
        else:
            incoming = telegram_messages(payload) if account.channel == "telegram" else meta_messages(account.channel, payload, account.external_id)
            return dispatch_batches(db, [(account, incoming)], payload)
        return {"accepted": True, "created": count}
    except (KeyError, ValueError, TypeError) as exc:
        raise HTTPException(422, "Événement invalide") from exc
