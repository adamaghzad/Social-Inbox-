"""End-to-end checks against the running Docker stack (STACK_E2E=1).

Synthetic data only: a new organization per run, a disabled account, no provider credentials.
Audit history is immutable, so fixture rows remain in the development database by design.
"""
import os
import time
from pathlib import Path
import httpx
import pytest
from .helpers import API_URL, SERVICES, service

READY_TIMEOUT = 300


HERE = Path(__file__).resolve().parent


def pytest_collection_modifyitems(config, items):
    # This hook sees every collected item in the session: only skip this directory's tests.
    if os.getenv("STACK_E2E") != "1":
        skip = pytest.mark.skip(reason="set STACK_E2E=1 and run inside the Compose network (scripts/stack_e2e.py)")
        for item in items:
            if HERE in Path(item.path).resolve().parents:
                item.add_marker(skip)


@pytest.fixture(scope="session", autouse=True)
def stack_ready():
    # The fail-closed phase runs with document-service stopped: assert that precondition instead of waiting for it.
    document_down = os.getenv("STACK_EXPECT_DOCUMENT_DOWN") == "1"
    if document_down:
        with pytest.raises(httpx.HTTPError):
            httpx.get(service("document")[0] + "/health/live", timeout=5)
    names = [name for name in SERVICES if not (document_down and name == "document")]
    targets = [API_URL + "/health/ready"] + [service(name)[0] + "/health/live" for name in names]
    deadline = time.monotonic() + READY_TIMEOUT
    pending = list(targets)
    while pending and time.monotonic() < deadline:
        for url in list(pending):
            try:
                if httpx.get(url, timeout=5).status_code == 200:
                    pending.remove(url)
            except httpx.HTTPError:
                pass
        if pending:
            time.sleep(3)
    if pending:
        pytest.fail("stack not ready: " + ", ".join(pending))


@pytest.fixture(scope="session")
def fixture_org():
    from app import db as database
    from app.models import Organization, User, Membership, Account, uid
    from app.security import passwords, encrypt
    run, password = uid()[:8], "Stack-e2e-" + uid()
    with database.transaction() as db:
        org = Organization(name="E2E microservices — données fictives")
        db.add(org)
        db.flush()
        user = User(name="Administrateur E2E", email=f"e2e-{run}@stack.test", password_hash=passwords.hash(password))
        db.add(user)
        db.flush()
        db.add(Membership(org_id=org.id, user_id=user.id, role="admin"))
        account = Account(org_id=org.id, channel="telegram", external_id="e2e-" + run, name="E2E — compte désactivé",
                          enabled=False, credentials=encrypt({}))
        db.add(account)
        db.flush()
        return {"org_id": org.id, "account_id": account.id, "email": user.email, "password": password}


@pytest.fixture(scope="session")
def api_client(fixture_org):
    client = httpx.Client(base_url=API_URL, timeout=120)
    response = client.post("/api/v1/auth/login", json={"email": fixture_org["email"], "password": fixture_org["password"]})
    assert response.status_code == 200, response.text
    client.headers["x-csrf-token"] = client.cookies.get("si_csrf")
    yield client
    client.post("/api/v1/auth/logout")
    client.close()
