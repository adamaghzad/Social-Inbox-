import hashlib
import hmac
import io
import json
from datetime import timedelta
import pytest
from sqlalchemy import select, text
from openpyxl import load_workbook
from app.models import (Message, Draft, Approval, Outbox, Membership, AuthSession, User, CategoryVersion, Job, Account, ExtractedRecord, AuditLog, now)
from app.services.jobs import run_reclassification
from app.security import decrypt, digest
from app.api.events import read_events
from .conftest import TEST_PASSWORD


def test_auth_csrf_logout_and_fake_storage_not_authoritative(api, factory):
    assert api.get("/api/v1/auth/me").json()["role"] == "admin"
    token = api.headers.pop("x-csrf-token")
    assert api.post("/api/v1/auth/logout").status_code == 403
    api.headers["x-csrf-token"] = token
    assert api.post("/api/v1/auth/logout", headers={"origin": "https://evil.invalid"}).status_code == 403
    assert api.post("/api/v1/auth/logout").status_code == 200
    api.cookies.set("si_authed", "1")
    assert api.get("/api/v1/messages").status_code == 401
    assert api.post("/api/v1/auth/login", json={"email": "admin@fixture.test", "password": "wrong-password"}).status_code == 401


def test_tenant_isolation_and_reader(api, make_message, factory, seeded):
    mid = make_message()
    assert api.get("/api/v1/messages/" + mid).status_code == 200
    api.login_as("outsider")
    assert api.get("/api/v1/messages/" + mid).status_code == 404
    assert api.get("/api/v1/messages").json()["total"] == 0
    api.login_as("reader")
    assert api.get("/api/v1/messages").status_code == 403
    assert api.get("/api/v1/statistics").status_code == 200
    body = api.get("/api/v1/bootstrap").json()
    assert body["messages"] == [] and body["team"] == []


def test_real_database_pagination_and_category_filter(api, make_message, factory, seeded):
    ids = [make_message("Pagination fixture " + str(i), sender="page-"+str(i)) for i in range(7)]
    with factory.begin() as db:
        for identity in ids[:3]:
            db.get(Message, identity).labels = [{"id": seeded["category"], "name": "Support", "score": .8, "risk": 0, "verdict": "sure"}]
    first = api.get("/api/v1/messages", params={"limit": 2, "offset": 0, "status": "pending"}).json()
    second = api.get("/api/v1/messages", params={"limit": 2, "offset": 2, "status": "pending"}).json()
    assert first["total"] == 7 and len(first["items"]) == 2
    assert {m["id"] for m in first["items"]}.isdisjoint({m["id"] for m in second["items"]})
    filtered = api.get("/api/v1/messages", params={"category": seeded["category"]}).json()
    assert filtered["total"] == 3
    assert api.get("/api/v1/bootstrap").json()["pendingTotal"] == 7


def test_server_critical_restriction(api, make_message):
    mid = make_message("Mise en demeure")
    response = api.post(f"/api/v1/messages/{mid}/drafts", json={"text": "Réponse à étudier"})
    assert response.status_code == 201, response.text
    draft = response.json()
    api.login_as("agent")
    assert api.post(f"/api/v1/drafts/{draft['id']}/approve", json={"version": draft["version"]}).status_code == 403
    api.login_as("senior")
    assert api.post(f"/api/v1/drafts/{draft['id']}/approve", json={"version": draft["version"]}).json()["status"] == "awaiting_second"
    api.login_as("admin")
    assert api.post(f"/api/v1/drafts/{draft['id']}/approve", json={"version": draft["version"]}).json()["status"] == "approved"
    assert api.post(f"/api/v1/drafts/{draft['id']}/send", json={"version": draft["version"]}).status_code == 202


def test_category_version_job_and_forbidden_auto_send(api, factory, seeded, make_message, ai):
    make_message()
    definition = {"name": "Stage", "desc": "Demande de stage", "pos": ["Recherche de stage"], "actions": {"autosend": True}}
    assert api.post("/api/v1/categories", json=definition).status_code == 422
    definition["actions"]["autosend"] = False
    result = api.post("/api/v1/categories", json=definition)
    assert result.status_code == 201, result.text
    data = result.json()
    run_reclassification(data["job_id"], factory, ai)
    job = api.get("/api/v1/jobs/" + data["job_id"]).json()
    assert job["status"] == "done" and job["processed"] == 1
    assert api.post("/api/v1/jobs/" + job["id"] + "/apply").status_code == 200
    assert api.post("/api/v1/jobs/" + job["id"] + "/cancel").json()["status"] == "rolled_back"
    response = api.put("/api/v1/categories/" + data["category"]["id"], json={**definition, "desc": "Nouvelle définition"})
    assert response.status_code == 200
    with factory() as db:
        versions = list(db.scalars(select(CategoryVersion).where(CategoryVersion.category_id == data["category"]["id"])))
        assert [v.version for v in versions] == [1, 2]


def test_webhook_verification_deduplication_and_threading(api, seeded, factory):
    account = seeded["accounts"]["telegram"]
    event = {"update_id": 1, "message": {"message_id": 8, "date": int(now().timestamp()), "chat": {"id": 42, "type": "private"}, "from": {"id": 42, "first_name": "Fixture"}, "text": "Bonjour"}}
    path = "/api/v1/webhooks/" + account
    assert api.post(path, json=event).status_code == 403
    headers = {"x-telegram-bot-api-secret-token": "fixture-webhook-secret-123456"}
    assert api.post(path, json=event, headers=headers).json()["created"] == 1
    assert api.post(path, json=event, headers=headers).json()["created"] == 0
    event["message"]["message_id"] = 9
    assert api.post(path, json=event, headers=headers).json()["created"] == 1
    rows = api.get("/api/v1/messages").json()["items"]
    assert len(rows) == 2  # Visible before model processing.
    with factory() as db:
        messages = list(db.scalars(select(Message)))
        assert messages[0].conversation_id == messages[1].conversation_id
        conversation_id = messages[0].conversation_id
    assert len(api.get(f"/api/v1/conversations/{conversation_id}/messages").json()) == 2
    api.login_as("outsider")
    assert api.get(f"/api/v1/conversations/{conversation_id}/messages").status_code == 404


def test_meta_signature_and_challenge(api, seeded):
    path = "/api/v1/webhooks/" + seeded["accounts"]["whatsapp"]
    params = {"hub.mode": "subscribe", "hub.verify_token": "fixture-verify", "hub.challenge": "12345"}
    assert api.get(path, params=params).text == "12345"
    params["hub.verify_token"] = "wrong"
    assert api.get(path, params=params).status_code == 403
    body = json.dumps({"entry": []}).encode()
    signature = "sha256=" + hmac.new(b"fixture-app-secret", body, hashlib.sha256).hexdigest()
    assert api.post(path, content=body, headers={"x-hub-signature-256": signature, "content-type": "application/json"}).status_code == 200
    assert api.post(path, content=body+b" ", headers={"x-hub-signature-256": signature}).status_code == 403


def test_spam_rules_team_accounts_stats(api, seeded, factory, make_message):
    rule = api.post("/api/v1/risk/rules", json={"condition": "Garantie", "terms": ["garantie"], "minimum": 2}).json()
    assert api.patch("/api/v1/risk/rules/"+rule["id"], json={"enabled": False}).status_code == 200
    assert api.post("/api/v1/spam/lists", json={"kind": "block", "value": "spam.test"}).status_code == 200
    assert api.post("/api/v1/spam/lists", json={"kind": "allow", "value": "trusted.test"}).status_code == 200
    assert len(api.get("/api/v1/spam/lists").json()) == 2
    mid = make_message()
    assert api.post(f"/api/v1/spam/{mid}/review", json={"action": "block"}).status_code == 200
    assert api.get("/api/v1/spam").json()["counters"]["blocked"] == 1
    assert api.get("/api/v1/bootstrap").json()["stats"]["quality"] == []
    member = api.post("/api/v1/team", json={"name": "New member", "email": "new@fixture.test", "password": TEST_PASSWORD, "role": "agent"})
    assert member.status_code == 201, member.text
    assert api.patch("/api/v1/team/"+member.json()["id"], json={"role": "senior", "active": True}).status_code == 200
    assert api.post("/api/v1/accounts", json={"channel": "telegram", "external_id": "new-bot", "name": "Bot", "credentials": {"bot_token": "test", "webhook_secret": "x"*24}}).status_code == 201
    assert "fixture-bot-token" not in api.get("/api/v1/accounts").text
    assert api.put("/api/v1/risk/policies", json={"sla_minutes": [1440,240,60,15], "autosend": True}).status_code == 422


def test_cv_export_is_real_excel_and_formula_safe(api, factory, seeded, make_message):
    mid = make_message()
    with factory.begin() as db:
        db.add(ExtractedRecord(org_id=seeded["org"], kind="cv", message_id=mid, dedup_key="fixture", data={"name": "=1+1", "skills": ["Python"], "availability": "2027-01", "email": "cv@fixture.test"}, expires_at=now()+timedelta(days=365)))
    rows = api.get("/api/v1/candidates", params={"skill": "Python"}).json()
    assert len(rows) == 1
    response = api.get("/api/v1/candidates/export.xlsx")
    assert response.status_code == 200
    workbook = load_workbook(io.BytesIO(response.content))
    assert workbook.active.cell(2, 1).value == "'=1+1"
    assert api.patch("/api/v1/candidates/"+rows[0]["id"], json={"status": "Entretien"}).status_code == 200
    api.login_as("agent")
    assert api.get("/api/v1/candidates").status_code == 403


def test_sse_event_scope_and_session_revocation(api, seeded, factory):
    with factory() as db:
        session = db.scalar(select(AuthSession).where(AuthSession.token_hash == digest(api.cookies.get("si_session"))))
        identity = session.id
    rows = read_events(seeded["org"], identity, 0)
    assert rows and all("id" in row for row in rows)
    api.post("/api/v1/auth/logout")
    assert read_events(seeded["org"], identity, 0) is None


def test_database_immutable_audit_via_migration(factory, seeded):
    # Exercise actual migration triggers, not only ORM listeners.
    import importlib.util
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("initial_migration", Path(__file__).parents[1]/"migrations/versions/0001_initial.py")
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    from sqlalchemy import create_engine
    with create_engine("sqlite://").begin() as connection:
        migration.op = Operations(MigrationContext.configure(connection))
        migration.upgrade()
        connection.execute(text("INSERT INTO organizations (id,name,retention_days,settings,created_at) VALUES (:org,'fixture',365,'{}',CURRENT_TIMESTAMP)"), {"org": seeded["org"]})
        connection.execute(text("INSERT INTO audit_logs (id,org_id,created_at,action,resource_id,details) VALUES ('immutable',:org,CURRENT_TIMESTAMP,'test','id','{}')"), {"org": seeded["org"]})
        with pytest.raises(Exception, match="immutable record"):
            connection.execute(text("UPDATE audit_logs SET action='tamper' WHERE id='immutable'"))
