import hashlib
import hmac
import json
import httpx
import pytest
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from app.config import settings
from app.models import Account, Message, Job, Outbox, now
from app.security import encrypt
from app.providers.channels import ChannelProvider, ProviderFailure
from app.services.workflow import create_draft, approve_draft, request_send
from .test_postgres import pg_factory

APP_ID = "123456"
APP_SECRET = "shared-fixture-app-secret"


@pytest.fixture
def shared(factory, seeded, monkeypatch):
    monkeypatch.setattr(settings(), "meta_webhook_apps", {APP_ID: {"app_secret": APP_SECRET, "verify_token": "shared-fixture-verification"}})
    with factory.begin() as db:
        first = db.get(Account, seeded["accounts"]["facebook"])
        first.config, first.identity_verified = {"app_id": APP_ID}, True
        first.credentials = encrypt({"app_secret": APP_SECRET, "access_token": "first-fixture-token", "verify_token": "first-fixture-verify"})
        second = Account(org_id=seeded["other"], channel="facebook", external_id="page-two", name="Other Page", enabled=True,
                         identity_verified=True, config={"app_id": APP_ID}, credentials=encrypt({"app_secret": APP_SECRET, "access_token": "second-fixture-token"}))
        db.add(second); db.flush()
        return {"first": first.id, "second": second.id}


def event(page, identity, text="Bonjour"):
    return {"id": page, "messaging": [{"sender": {"id": "customer-"+page}, "recipient": {"id": page},
            "timestamp": int(now().timestamp()*1000), "message": {"mid": identity, "text": text}}]}


def send(api, payload, secret=APP_SECRET):
    body = json.dumps(payload).encode()
    signature = "sha256="+hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return api.post("/api/v1/webhooks/meta/"+APP_ID, content=body, headers={"x-hub-signature-256": signature})


def test_shared_app_verifies_and_routes_each_page_to_its_organization(api, factory, seeded, shared):
    path = "/api/v1/webhooks/meta/"+APP_ID
    params = {"hub.mode": "subscribe", "hub.verify_token": "shared-fixture-verification", "hub.challenge": "42"}
    assert api.get(path, params=params).text == "42"
    assert api.get(path, params={**params, "hub.verify_token": "خطأ"}).status_code == 403
    payload = {"object": "page", "org_id": seeded["other"], "entry": [event("account-facebook", "one"), event("page-two", "two"), event("unconnected", "ignored")]}
    assert send(api, payload, "wrong-secret").status_code == 403
    assert send(api, payload).json()["created"] == 2
    assert send(api, payload).json()["created"] == 0
    with factory() as db:
        messages = list(db.scalars(select(Message)))
        assert {(m.org_id, m.account_id) for m in messages} == {(seeded["org"], shared["first"]), (seeded["other"], shared["second"])}
        assert db.scalar(select(func.count()).select_from(Job)) == 2
    assert api.get("/api/v1/messages").json()["total"] == 1
    api.login_as("outsider")
    assert api.get("/api/v1/messages").json()["total"] == 1


@pytest.mark.parametrize("misconfiguration", ["unverified", "secret", "disabled"])
def test_shared_callback_fails_closed_or_ignores_disabled_accounts(api, factory, shared, misconfiguration):
    with factory.begin() as db:
        second = db.get(Account, shared["second"])
        if misconfiguration == "unverified": second.identity_verified = False
        elif misconfiguration == "secret": second.credentials = encrypt({"app_secret": "wrong-secret"})
        else: second.enabled = False
    result = send(api, {"object": "page", "entry": [event("account-facebook", "one"), event("page-two", "two")]})
    assert result.status_code == (200 if misconfiguration == "disabled" else 503)
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(Message)) == (1 if misconfiguration == "disabled" else 0)


def test_shared_invalid_batch_cannot_commit_first_tenants_message(api, factory, shared):
    result = send(api, {"object": "page", "entry": [event("account-facebook", "one"), event("page-two", "two", None)]})
    assert result.status_code == 422
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(Message)) == 0


def test_unverified_duplicate_identity_cannot_hijack_or_deny_registered_page(api, factory, seeded, shared):
    with factory.begin() as db:
        db.add(Account(org_id=seeded["other"], channel="facebook", external_id="account-facebook", name="Unverified claim",
                       config={"app_id": APP_ID}, credentials=encrypt({"app_secret": "forged-secret"}), identity_verified=False))
    result = send(api, {"object": "page", "entry": [event("account-facebook", "one")]})
    assert result.status_code == 200 and result.json()["created"] == 1
    with factory() as db:
        assert db.scalar(select(Message.org_id)) == seeded["org"]


def test_shared_page_receipt_cannot_reconcile_another_tenants_outbox(api, factory, seeded, actor, shared):
    assert send(api, {"object": "page", "entry": [event("page-two", "two")]}).status_code == 200
    with factory.begin() as db:
        message = db.scalar(select(Message))
        message.spam_verdict = "legitimate"
        p = actor(db, "outsider")
        draft = create_draft(db, p.org_id, message.id, p.user.id, p.role, text="Réponse manuelle")
        approve_draft(db, p, draft.id, draft.version)
        row = request_send(db, p, draft.id, draft.version)
        row.status = message.status = "unknown"
        identity, key = row.id, row.idempotency_key
    payload = {"object": "page", "entry": [{"id": "account-facebook", "messaging": [{"recipient": {"id": "customer-page-two"}, "message": {"is_echo": True, "mid": "fake", "metadata": key}}]}]}
    assert send(api, payload).status_code == 200
    with factory() as db:
        assert db.get(Outbox, identity).status == "unknown"


def test_shared_whatsapp_callback_routes_phone_ids_with_account_derived_tenants(api, factory, seeded, shared):
    with factory.begin() as db:
        first = db.get(Account, seeded["accounts"]["whatsapp"])
        first.config, first.identity_verified = {"app_id": APP_ID}, True
        first.credentials = encrypt({"app_secret": APP_SECRET, "access_token": "fixture"})
        db.add(Account(org_id=seeded["other"], channel="whatsapp", external_id="phone-two", name="Other phone", identity_verified=True,
                       config={"app_id": APP_ID}, credentials=encrypt({"app_secret": APP_SECRET, "access_token": "fixture"})))
    changes = [{"value": {"metadata": {"phone_number_id": phone}, "messages": [{"id": "same-id", "from": "212600000000", "timestamp": str(int(now().timestamp())), "type": "text", "text": {"body": "Bonjour"}}]}} for phone in ("account-whatsapp", "phone-two")]
    response = send(api, {"object": "whatsapp_business_account", "entry": [{"id": "waba", "changes": changes}]})
    assert response.status_code == 200 and response.json()["created"] == 2
    with factory() as db:
        assert {message.org_id for message in db.scalars(select(Message))} == {seeded["org"], seeded["other"]}


@pytest.mark.parametrize("channel", ["facebook", "whatsapp"])
def test_meta_probe_verifies_token_bound_identity(channel):
    from .test_providers import account
    seen = []
    def transport(request):
        seen.append(request)
        return httpx.Response(200, json={"id": "account-id"})
    provider = ChannelProvider(account(channel), httpx.Client(transport=httpx.MockTransport(transport)))
    assert provider.probe()["identity_verified"]
    assert seen[0].url.path.endswith("/me" if channel == "facebook" else "/account-id")
    wrong = ChannelProvider(account(channel), httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"id": "another-page"}))))
    with pytest.raises(ProviderFailure, match="identity_mismatch"): wrong.probe()


def test_changing_credentials_invalidates_shared_identity_verification(api, factory, seeded, shared):
    result = api.put("/api/v1/accounts/"+shared["first"], json={"name": "Updated", "channel": "facebook", "external_id": "account-facebook", "credentials": {
        "access_token": "new-fixture-token", "app_secret": APP_SECRET, "verify_token": "fixture-verify"}, "config": {"app_id": APP_ID}})
    assert result.status_code == 200
    assert result.json()["identity_verified"] is False


def test_duplicate_binding_is_rejected_before_external_subscription_change(api, seeded, shared, monkeypatch):
    from app.api import routes
    effects = []
    class FixtureProvider:
        def probe(self): return {"ok": True, "identity_verified": True}
        def configure_webhook(self, _):
            effects.append("external callback changed")
            return {"ok": True}
    monkeypatch.setattr(routes, "get_provider", lambda _: FixtureProvider())
    api.login_as("outsider")
    result = api.post("/api/v1/accounts", json={"channel": "facebook", "external_id": "account-facebook", "name": "Duplicate claim",
        "credentials": {"access_token": "fixture", "app_secret": APP_SECRET, "verify_token": "fixture"}, "config": {"app_id": APP_ID}})
    assert result.status_code == 201
    assert api.post("/api/v1/accounts/"+result.json()["id"]+"/connect").status_code == 409
    assert effects == []


@pytest.mark.postgres
def test_two_active_verified_organizations_cannot_claim_same_meta_identity(pg_factory):
    from app.models import Organization
    with pg_factory.begin() as db:
        first, second = Organization(name="First"), Organization(name="Second")
        db.add_all([first, second]); db.flush()
        organizations = [first.id, second.id]
        db.add(Account(org_id=first.id, channel="facebook", external_id="same-page", name="First", credentials=encrypt({}), identity_verified=True))
    with pytest.raises(IntegrityError):
        with pg_factory.begin() as db:
            db.add(Account(org_id=organizations[1], channel="facebook", external_id="same-page", name="Second", credentials=encrypt({}), identity_verified=True))
