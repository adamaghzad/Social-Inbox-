from datetime import timedelta
import pytest
from fastapi import HTTPException
from sqlalchemy import select
from app.models import Message, Draft, Outbox, Approval, Membership, User, Conversation, Contact, Account, Attachment, AuditLog, now
from app.services import workflow as w
from app.services.delivery import deliver, recover_uncertain
from app.providers.channels import ProviderFailure


def draft_for(factory, actor, message_id, text="Bonjour, merci pour votre message.", role="admin"):
    with factory.begin() as db:
        p = actor(db, role)
        d = w.create_draft(db, p.org_id, message_id, p.user.id, p.role, text=text)
        return d.id, d.version


def approve(factory, actor, draft, role="admin"):
    with factory.begin() as db:
        return w.approve_draft(db, actor(db, role), *draft).status


def enqueue(factory, actor, draft, role="admin", template=None):
    with factory.begin() as db:
        return w.request_send(db, actor(db, role), *draft, template).id


class RecordingProvider:
    def __init__(self, failure=None):
        self.calls = []
        self.failure = failure

    def send(self, recipient, text, key, **kwargs):
        self.calls.append((recipient, text, key, kwargs))
        if self.failure:
            raise self.failure
        return "provider-message-id"


def test_approval_delivery_exactly_once(factory, actor, make_message):
    mid = make_message()
    draft = draft_for(factory, actor, mid)
    assert approve(factory, actor, draft, "agent") == "approved"
    oid = enqueue(factory, actor, draft, "agent")
    assert enqueue(factory, actor, draft, "agent") == oid
    provider = RecordingProvider()
    deliver(oid, factory, lambda _: provider)
    deliver(oid, factory, lambda _: provider)
    assert len(provider.calls) == 1
    with factory() as db:
        assert db.get(Outbox, oid).status == "sent"
        assert db.get(Message, mid).status == "sent"
        with pytest.raises(HTTPException):
            w.create_draft(db, actor(db).org_id, mid, actor(db).user.id, "admin", text="edit")


def test_critical_two_distinct_approvers_admin_second(factory, actor, make_message):
    mid = make_message("Mise en demeure")
    draft = draft_for(factory, actor, mid)
    with pytest.raises(HTTPException) as error:
        approve(factory, actor, draft, "agent")
    assert error.value.status_code == 403
    assert approve(factory, actor, draft, "senior") == "awaiting_second"
    with pytest.raises(HTTPException):
        approve(factory, actor, draft, "senior")
    with pytest.raises(HTTPException):
        enqueue(factory, actor, draft)
    assert approve(factory, actor, draft, "admin") == "approved"
    assert enqueue(factory, actor, draft)
    with factory() as db:
        rows = list(db.scalars(select(Approval)))
        assert rows[0].user_id != rows[1].user_id
        assert rows[1].role == "admin"
        assert all("Bonjour" not in r.final_text for r in rows)


def test_admin_first_still_needs_distinct_admin_second(factory, actor, make_message):
    draft = draft_for(factory, actor, make_message("lawyer"))
    approve(factory, actor, draft)
    with pytest.raises(HTTPException) as error:
        approve(factory, actor, draft, "senior")
    assert error.value.status_code == 403
    assert approve(factory, actor, draft, "admin2") == "approved"


def test_draft_edit_invalidates_approval_and_queued_send(factory, actor, make_message):
    mid = make_message()
    first = draft_for(factory, actor, mid)
    approve(factory, actor, first)
    oid = enqueue(factory, actor, first)
    second = draft_for(factory, actor, mid, "Texte modifié")
    assert second[1] == 2
    with pytest.raises(HTTPException):
        approve(factory, actor, first)
    with pytest.raises(HTTPException):
        enqueue(factory, actor, second)
    with factory() as db:
        assert db.get(Outbox, oid).status == "cancelled"
        assert db.get(Draft, first[0]).status == "superseded"
    approve(factory, actor, second)
    assert enqueue(factory, actor, second) == oid


@pytest.mark.parametrize("verdict", ["spam", "quarantine", "automatic", "pending", "suspects", "newsletters"])
def test_never_draft_spam(factory, actor, make_message, verdict):
    mid = make_message()
    with factory.begin() as db:
        db.get(Message, mid).spam_verdict = verdict
    with pytest.raises(HTTPException):
        draft_for(factory, actor, mid)


def test_unsafe_attachments_and_empty_drafts(factory, actor, make_message):
    mid = make_message()
    with pytest.raises(HTTPException):
        draft_for(factory, actor, mid, " ")
    with factory.begin() as db:
        db.add(Attachment(org_id=actor(db).org_id, message_id=mid, filename="malware.exe", mime="application/octet-stream", av_status="infected"))
    with pytest.raises(HTTPException):
        draft_for(factory, actor, mid)


def test_critical_no_ai_draft_and_sensitive_role(factory, actor, make_message, ai):
    critical, high = make_message("avocat"), make_message("remboursement")
    with factory.begin() as db:
        p = actor(db)
        with pytest.raises(HTTPException):
            w.create_draft(db, p.org_id, critical, p.user.id, p.role, ai=ai)
    with pytest.raises(HTTPException):
        draft_for(factory, actor, high, role="agent")
    class ForbiddenAI:
        def embed(self, *_): raise AssertionError("unauthorized generation reached AI")
        def structured(self, *_): raise AssertionError("unauthorized generation reached AI")
    with factory.begin() as db:
        p = actor(db, "agent")
        with pytest.raises(HTTPException) as denied:
            w.create_draft(db, p.org_id, high, p.user.id, p.role, ai=ForbiddenAI())
        assert denied.value.status_code == 403


@pytest.mark.parametrize("change", ["approver_role", "approver_active", "user_active", "requester_role", "risk", "recipient", "account_disabled"])
def test_send_time_revalidation(factory, actor, make_message, change):
    mid = make_message()
    draft = draft_for(factory, actor, mid)
    approve(factory, actor, draft, "senior")
    oid = enqueue(factory, actor, draft, "agent")
    with factory.begin() as db:
        m = db.get(Message, mid)
        if change == "approver_role": actor(db, "senior").membership.role = "reader"
        if change == "approver_active": actor(db, "senior").membership.active = False
        if change == "user_active": actor(db, "senior").user.active = False
        if change == "requester_role": actor(db, "agent").membership.role = "reader"
        if change == "risk": db.get(Conversation, m.conversation_id).risk = 3
        if change == "recipient": db.get(Contact, db.get(Conversation, m.conversation_id).contact_id).external_id = "different"
        if change == "account_disabled": db.get(Account, m.account_id).enabled = False
    provider = RecordingProvider()
    deliver(oid, factory, lambda _: provider)
    assert provider.calls == []
    with factory() as db:
        assert db.get(Outbox, oid).status == "cancelled"


def test_edit_commitments_raise_risk_and_risk_never_falls(factory, actor, make_message):
    mid = make_message()
    draft_for(factory, actor, mid, "Nous vous remboursons sous 5 jours.")
    with factory() as db:
        assert db.get(Message, mid).risk == 2
    draft_for(factory, actor, mid, "Bonjour")
    with factory.begin() as db:
        message = db.get(Message, mid)
        conv = db.get(Conversation, message.conversation_id)
        assert w.recompute_risk(db, message, conv) == 2


@pytest.mark.parametrize("channel", ["whatsapp", "facebook"])
def test_expired_window(factory, actor, make_message, channel):
    mid = make_message(channel=channel)
    draft = draft_for(factory, actor, mid)
    approve(factory, actor, draft)
    with factory.begin() as db:
        m = db.get(Message, mid)
        db.get(Conversation, m.conversation_id).last_inbound_at = now()-timedelta(hours=24)
    with pytest.raises(HTTPException):
        enqueue(factory, actor, draft)


def test_approved_template_exact_text(factory, actor, make_message):
    mid = make_message(channel="whatsapp")
    draft = draft_for(factory, actor, mid, "Votre demande est en cours.")
    approve(factory, actor, draft)
    template = {"name": "update", "language": "fr", "text": "Votre demande est en cours.", "components": []}
    with factory.begin() as db:
        m = db.get(Message, mid)
        db.get(Conversation, m.conversation_id).last_inbound_at = now()-timedelta(hours=25)
        db.get(Account, m.account_id).config = {"approved_templates": [template]}
    assert enqueue(factory, actor, draft, template=template)


@pytest.mark.parametrize("failure,status", [(ProviderFailure("timeout", ambiguous=True), "unknown"), (ProviderFailure("429", retryable=True), "queued"), (ProviderFailure("400"), "failed")])
def test_delivery_failures(factory, actor, make_message, failure, status):
    draft = draft_for(factory, actor, make_message())
    approve(factory, actor, draft)
    oid = enqueue(factory, actor, draft)
    provider = RecordingProvider(failure)
    deliver(oid, factory, lambda _: provider)
    with factory() as db:
        assert db.get(Outbox, oid).status == status
    deliver(oid, factory, lambda _: provider)
    assert len(provider.calls) == 1  # Unknown/failed or scheduled backoff cannot resend immediately.


def test_crashed_send_becomes_unknown(factory, actor, make_message):
    mid = make_message()
    draft = draft_for(factory, actor, mid)
    approve(factory, actor, draft)
    oid = enqueue(factory, actor, draft)
    with factory.begin() as db:
        row = db.get(Outbox, oid)
        row.status, row.next_attempt = "sending", now()-timedelta(minutes=6)
        db.get(Message, mid).status = "sending"
    with factory.begin() as db:
        recover_uncertain(db)
    with factory() as db:
        assert db.get(Outbox, oid).status == "unknown"


def test_new_sender_block_is_rechecked_before_delivery(factory, actor, make_message):
    from app.models import ListEntry
    mid = make_message()
    draft = draft_for(factory, actor, mid)
    approve(factory, actor, draft)
    oid = enqueue(factory, actor, draft)
    with factory.begin() as db:
        message = db.get(Message, mid)
        db.add(ListEntry(org_id=message.org_id, kind="block", value=message.sender))
    provider = RecordingProvider()
    deliver(oid, factory, lambda _: provider)
    assert provider.calls == []
    with factory() as db:
        assert db.get(Outbox, oid).status == "cancelled"


def test_reject_escalate_and_sla(factory, actor, make_message):
    mid = make_message()
    draft_for(factory, actor, mid)
    with factory.begin() as db:
        p = actor(db)
        w.reject_or_escalate(db, p, mid, "escalate")
        assert db.get(Message, mid).risk == 2
        db.get(Message, mid).due_at = now()-timedelta(minutes=1)
    with factory.begin() as db:
        w.sweep_sla(db)
        db.flush()
        w.sweep_sla(db)
    with factory.begin() as db:
        assert len(list(db.scalars(select(AuditLog).where(AuditLog.action == "sla.breached")))) == 1
        w.reject_or_escalate(db, actor(db), mid, "reject")
        assert db.get(Message, mid).status == "rejected"
