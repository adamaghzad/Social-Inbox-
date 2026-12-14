"""Real PostgreSQL locking tests. Never run against the application database."""
import os
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
import pytest
from sqlalchemy import create_engine, text, select
from sqlalchemy.orm import sessionmaker
from fastapi import HTTPException
from app.db import Base
from app.models import Organization, User, Membership, Account, Message, Draft, Approval, Outbox, now
from app.security import Principal, encrypt
from app.providers.channels import Incoming
from app.services.processing import ingest
from app.services.workflow import create_draft, approve_draft, request_send
from app.services.delivery import deliver
from .conftest import PASSWORD_HASH

pytestmark = pytest.mark.postgres


@pytest.fixture
def pg_factory():
    url = os.environ.get("TEST_POSTGRES_URL")
    if not url:
        pytest.skip("TEST_POSTGRES_URL is not configured")
    engine = create_engine(url)
    schema = "test_" + uuid.uuid4().hex
    with engine.begin() as connection:
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        connection.execute(text(f"CREATE SCHEMA {schema}"))
    scoped_engine = create_engine(url, connect_args={"options": f"-csearch_path={schema},public"})
    # Do not let checkfirst discover same-named migrated tables in public through search_path.
    # Every test schema is new, so unconditional DDL guarantees actual isolation in CI too.
    Base.metadata.create_all(scoped_engine, checkfirst=False)
    factory = sessionmaker(scoped_engine, expire_on_commit=False)
    yield factory
    scoped_engine.dispose()
    with engine.begin() as connection:
        connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))
    engine.dispose()


def initialize(factory):
    with factory.begin() as db:
        org = Organization(name="PostgreSQL fixture")
        user = User(email="pg@fixture.test", name="Admin", password_hash=PASSWORD_HASH)
        db.add_all([org, user]); db.flush()
        member = Membership(org_id=org.id, user_id=user.id, role="admin")
        account = Account(org_id=org.id, channel="telegram", external_id="bot", name="Fixture", credentials=encrypt({}))
        db.add_all([member, account]); db.flush()
        mid, _ = ingest(db, account, Incoming("1", "chat", "chat", "Fixture", "Bonjour", now()))
        mid.spam_verdict, mid.status = "legitimate", "awaiting_approval"
        draft = create_draft(db, org.id, mid.id, user.id, "admin", text="Bonjour")
        return org.id, user.id, member.id, account.id, mid.id, draft.id


def principal(db, uid, membership):
    return Principal(db.get(User, uid), db.get(Membership, membership), None)


def test_postgres_concurrent_duplicate_ingestion(pg_factory):
    org, uid, member, aid, mid, did = initialize(pg_factory)
    barrier = threading.Barrier(2)
    def receive():
        barrier.wait()
        with pg_factory.begin() as db:
            account = db.get(Account, aid)
            return ingest(db, account, Incoming("2", "chat", "chat", "Fixture", "Deuxième message", now()))[1]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: receive(), range(2)))
    assert sorted(results) == [False, True]
    with pg_factory() as db:
        assert len(list(db.scalars(select(Message)))) == 2


def test_postgres_two_workers_send_once(pg_factory):
    org, uid, member, aid, mid, did = initialize(pg_factory)
    with pg_factory.begin() as db:
        p = principal(db, uid, member)
        approve_draft(db, p, did, 1)
        oid = request_send(db, p, did, 1).id
    calls, call_lock = [], threading.Lock()
    class Provider:
        def send(self, *args, **kwargs):
            with call_lock: calls.append(args)
            time.sleep(.15)
            return "observed-provider-id"
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: deliver(oid, pg_factory, lambda _: Provider()), range(2)))
    assert len(calls) == 1
    with pg_factory() as db:
        assert db.get(Outbox, oid).status == "sent"


def test_postgres_concurrent_edit_and_approve_never_sends_stale_text(pg_factory):
    org, uid, member, aid, mid, did = initialize(pg_factory)
    barrier = threading.Barrier(2)
    def edit():
        barrier.wait()
        with pg_factory.begin() as db:
            create_draft(db, org, mid, uid, "admin", text="Nouveau texte")
    def approve():
        barrier.wait()
        try:
            with pg_factory.begin() as db:
                p = principal(db, uid, member)
                approve_draft(db, p, did, 1)
                request_send(db, p, did, 1)
        except HTTPException as exc:
            assert exc.status_code == 409
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(edit), pool.submit(approve)]
        for future in futures: future.result()
    with pg_factory() as db:
        outbox = db.scalar(select(Outbox))
        assert outbox is None or outbox.status == "cancelled"
        assert db.get(Draft, did).status == "superseded"
