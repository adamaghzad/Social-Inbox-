import hashlib
import hmac
import json
import threading
from concurrent.futures import ThreadPoolExecutor
import pytest
from fastapi import HTTPException
from sqlalchemy import select, func
from app.models import Organization, Message, Job, RateLimit
from app.security import throttle
from .test_postgres import pg_factory


def test_throttling_does_not_commit_pending_business_data(factory):
    with factory() as db:
        db.add(Organization(name="must-roll-back"))
        throttle(db, "independent-counter", limit=1)
        db.rollback()
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(Organization)) == 0
        assert db.scalar(select(RateLimit.count)) == 1
        with pytest.raises(HTTPException) as limited:
            throttle(db, "independent-counter", limit=1)
        assert limited.value.status_code == 429


def test_invalid_webhook_batch_never_partially_commits(api, seeded, factory):
    payload = {"entry": [{"changes": [{"value": {
        "metadata": {"phone_number_id": "account-whatsapp"},
        "messages": [
            {"id": "first", "from": "111", "timestamp": "1800000000", "type": "text", "text": {"body": "Bonjour"}},
            {"id": "second", "from": "222", "timestamp": "1800000000", "type": "text", "text": {"body": None}},
        ],
    }}]}]}
    body = json.dumps(payload).encode()
    signature = "sha256=" + hmac.new(b"fixture-app-secret", body, hashlib.sha256).hexdigest()
    result = api.post("/api/v1/webhooks/" + seeded["accounts"]["whatsapp"], content=body,
                      headers={"x-hub-signature-256": signature, "content-type": "application/json"})
    assert result.status_code == 422
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(Message)) == 0
        assert db.scalar(select(func.count()).select_from(Job)) == 0
        assert db.scalar(select(func.count()).select_from(RateLimit)) >= 2


@pytest.mark.postgres
def test_concurrent_first_sender_counter_is_atomic(pg_factory):
    barrier = threading.Barrier(8)
    def attempt(_):
        barrier.wait()
        with pg_factory() as db:
            try:
                throttle(db, "same-new-sender", limit=3)
                return True
            except HTTPException as exc:
                assert exc.status_code == 429
                return False
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(attempt, range(8)))
    assert results.count(True) == 3
    with pg_factory() as db:
        assert db.scalar(select(RateLimit.count)) == 8
