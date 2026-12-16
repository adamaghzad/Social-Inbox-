"""Inbound pipeline through beat → Redis → worker-ingest, with both shadow services."""
import pytest
from .helpers import CRITICAL, LEGITIMATE, SPAM, audit_details, ingest_processed, load

pytestmark = pytest.mark.stack


def test_legitimate_message_uses_both_shadows(fixture_org):
    from app.models import Message
    mid = ingest_processed(fixture_org, LEGITIMATE)
    message = load(Message, mid)
    assert message.spam_verdict == "legitimate"
    assert message.status in {"awaiting_approval", "escalated"}
    details = audit_details(fixture_org["org_id"], "message.analyzed", mid)
    assert details["spam_shadow"] == "matched"
    assert details["risk_shadow"] == "matched"


def test_noreply_is_filtered_with_spam_shadow(fixture_org):
    from sqlalchemy import select
    from app import db as database
    from app.models import Draft, Message
    mid = ingest_processed(fixture_org, "Notification automatique", sender="noreply@stack.test")
    message = load(Message, mid)
    assert message.spam_verdict == "automatic" and message.status == "spam"
    assert audit_details(fixture_org["org_id"], "message.filtered", mid)["spam_shadow"] == "matched"
    with database.SessionLocal() as db:
        assert db.scalar(select(Draft).where(Draft.message_id == mid)) is None


def test_spam_text_is_filtered(fixture_org):
    from app.models import Message
    mid = ingest_processed(fixture_org, SPAM, sender="promo-e2e")
    assert load(Message, mid).spam_verdict == "spam"
    assert audit_details(fixture_org["org_id"], "message.filtered", mid)["spam_shadow"] == "matched"


def test_critical_message_escalates(fixture_org):
    from app.models import Message
    mid = ingest_processed(fixture_org, CRITICAL)
    message = load(Message, mid)
    assert message.risk == 3 and message.status == "escalated"
    assert audit_details(fixture_org["org_id"], "message.analyzed", mid)["risk_shadow"] == "matched"
