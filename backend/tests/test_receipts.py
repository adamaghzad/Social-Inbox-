import pytest
from sqlalchemy import select
from app.models import Account, Message, Outbox, Draft
from app.services.processing import delivery_receipts
from .test_workflow import draft_for, approve, enqueue


@pytest.mark.parametrize("channel", ["whatsapp", "facebook"])
def test_signed_provider_receipt_reconciles_unknown_without_downgrading_delivery(factory, seeded, actor, make_message, channel):
    mid = make_message(channel=channel)
    draft = draft_for(factory, actor, mid)
    approve(factory, actor, draft)
    oid = enqueue(factory, actor, draft)
    with factory.begin() as db:
        row = db.get(Outbox, oid); row.status = "unknown"
        db.get(Message, mid).status = "unknown"
        key, recipient = row.idempotency_key, row.recipient
    with factory.begin() as db:
        account = db.get(Account, seeded["accounts"][channel])
        if channel == "whatsapp":
            payload = {"entry": [{"changes": [{"value": {"metadata": {"phone_number_id": account.external_id}, "statuses": [{"id": "provider-id", "biz_opaque_callback_data": key, "recipient_id": recipient, "status": "delivered"}]}}]}]}
        else:
            payload = {"entry": [{"id": account.external_id, "messaging": [{"recipient": {"id": recipient}, "message": {"is_echo": True, "mid": "provider-id", "metadata": key}}]}]}
        delivery_receipts(db, account, payload)
        if channel == "facebook":
            delivery_receipts(db, account, {"entry": [{"id": account.external_id, "messaging": [{"delivery": {"mids": ["provider-id"]}}]}]})
        db.flush()
        assert db.get(Outbox, oid).status == "delivered"
        assert db.get(Draft, draft[0]).status == "sent"
        if channel == "whatsapp":
            payload["entry"][0]["changes"][0]["value"]["statuses"][0]["status"] = "sent"
        delivery_receipts(db, account, payload)
        assert db.get(Outbox, oid).status == "delivered"
