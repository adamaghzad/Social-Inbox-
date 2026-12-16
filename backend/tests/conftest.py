import os
os.environ["SECRET_KEY"] = "fixture-key-only-not-for-deployment-123456789"
os.environ["DATABASE_URL"] = "sqlite:///./test-bootstrap.db"
# Unit tests never reach internal services, whatever a developer's .env contains; tests opt in with monkeypatch.
for name in ("RISK_SHADOW_URL", "SPAM_SHADOW_URL", "DOCUMENT_SERVICE_URL"):
    os.environ[name] = ""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app import db as database
from app.db import Base, get_db
from app.main import app
from app.models import Organization, User, Membership, Account, Category, CategoryVersion, Message, now
from app.security import passwords, encrypt, Principal
from app.providers.channels import Incoming
from app.services.processing import ingest
from app.providers.ai import ClassificationOutput, ReplyOutput, CVOutput, get_ai

TEST_PASSWORD = "Fixture-password-123!"
PASSWORD_HASH = passwords.hash(TEST_PASSWORD)


@pytest.fixture
def factory(tmp_path, monkeypatch):
    engine = create_engine("sqlite:///" + str(tmp_path / "test.db"), connect_args={"check_same_thread": False})
    from sqlalchemy import event
    @event.listens_for(engine, "connect")
    def fk(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(database, "SessionLocal", factory)
    monkeypatch.setattr(database, "engine", engine)
    def dependency():
        with factory() as db:
            try:
                yield db
                db.commit()
            except Exception:
                db.rollback()
                raise
    app.dependency_overrides[get_db] = dependency
    yield factory
    app.dependency_overrides.clear()
    engine.dispose()


@pytest.fixture
def seeded(factory):
    with factory.begin() as db:
        org = Organization(name="Fixture organization")
        other = Organization(name="Other tenant")
        db.add_all([org, other])
        db.flush()
        users = {}
        for role in ["agent", "senior", "admin", "admin2", "reader"]:
            user = User(name=role, email=role + "@fixture.test", password_hash=PASSWORD_HASH)
            db.add(user)
            db.flush()
            db.add(Membership(org_id=org.id, user_id=user.id, role="admin" if role == "admin2" else role))
            users[role] = user.id
        outsider = User(name="outsider", email="outsider@fixture.test", password_hash=PASSWORD_HASH)
        db.add(outsider)
        db.flush()
        db.add(Membership(org_id=other.id, user_id=outsider.id, role="admin"))
        users["outsider"] = outsider.id
        accounts = {}
        for channel in ["email", "telegram", "whatsapp", "facebook"]:
            account = Account(org_id=org.id, channel=channel, external_id="mail@fixture.test" if channel == "email" else "account-" + channel,
                              name=channel, credentials=encrypt({"bot_token": "fixture-bot-token", "webhook_secret": "fixture-webhook-secret-123456", "access_token": "fixture-access-token", "app_secret": "fixture-app-secret", "verify_token": "fixture-verify"}))
            db.add(account)
            db.flush()
            accounts[channel] = account.id
        cat = Category(org_id=org.id, name="Support", definition={"desc": "Assistance technique", "risk": 0, "pos": ["Besoin d'aide"], "neg": [], "kw": [], "attachments": [], "actions": {"autosend": False, "draft": True}})
        db.add(cat)
        db.flush()
        db.add(CategoryVersion(org_id=org.id, category_id=cat.id, version=1, definition=cat.definition))
        return {"org": org.id, "other": other.id, "users": users, "accounts": accounts, "category": cat.id}


@pytest.fixture
def actor(seeded):
    def make(db, role="admin"):
        user = db.get(User, seeded["users"][role])
        from sqlalchemy import select
        membership = db.scalar(select(Membership).where(Membership.user_id == user.id))
        return Principal(user, membership, None)
    return make


@pytest.fixture
def api(factory, seeded):
    client = TestClient(app)
    def login(role="admin"):
        response = client.post("/api/v1/auth/login", json={"email": role + "@fixture.test", "password": TEST_PASSWORD})
        assert response.status_code == 200, response.text
        client.headers["x-csrf-token"] = client.cookies.get("si_csrf")
        return client
    login()
    client.login_as = login
    yield client
    client.close()


@pytest.fixture
def make_message(factory, seeded):
    def create(text="Bonjour, besoin d'aide", channel="telegram", provider_id=None, sender="client", attachments=None, legitimate=True):
        from app.models import uid
        with factory.begin() as db:
            account = db.get(Account, seeded["accounts"][channel])
            message, _ = ingest(db, account, Incoming(provider_id or uid(), sender, sender, "Fixture client", text, now(), attachments=attachments or []))
            if legitimate:
                message.spam_verdict, message.status = "legitimate", "awaiting_approval"
            return message.id
    return create


class FixtureAI:
    """Explicit deterministic fixture. No production code can select this provider."""
    def embed(self, texts):
        return [[1.0] + [0.0]*1023 for _ in texts]

    def structured(self, instruction, data, schema):
        if schema is ClassificationOutput:
            return ClassificationOutput(category_ids=[c["id"] for c in data["candidates"]], risk=0, language="fr", reasons=["Fixture analysis"])
        if schema is ReplyOutput:
            return ReplyOutput(text="Bonjour, nos horaires sont de 9 h à 18 h.", source_ids=[data["sources"][0]["id"]], missing_information=[], commitments=[], language="fr", confidence=.8)
        if schema is CVOutput:
            return CVOutput(name="Sanae Alaoui", skills=["Python", "InventedSkill"], email="sanae@example.test")
        raise AssertionError(schema)


@pytest.fixture
def ai():
    provider = FixtureAI()
    app.dependency_overrides[get_ai] = lambda: provider
    return provider
