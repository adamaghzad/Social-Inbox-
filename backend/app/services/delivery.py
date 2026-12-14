from datetime import timedelta
from fastapi import HTTPException
from sqlalchemy import select
from ..models import Outbox, Message, Draft, now, utc
from ..security import audit
from ..providers.channels import ProviderFailure
from .workflow import validate_delivery, lock_message


def deliver(outbox_id, session_factory, provider_factory):
    # Commit intent before any network call. A crashed 'sending' attempt becomes unknown.
    with session_factory.begin() as db:
        initial = db.get(Outbox, outbox_id)
        if not initial:
            return
        message, _ = lock_message(db, initial.org_id, initial.message_id)
        row = db.scalar(select(Outbox).where(Outbox.id == outbox_id).with_for_update().execution_options(populate_existing=True))
        if row.status != "queued" or utc(row.next_attempt) > now():
            return
        try:
            validate_delivery(db, row)
        except HTTPException:
            row.status, row.error = "cancelled", "authorization_or_policy_changed"
            message.status = "awaiting_approval"
            audit(db, row.org_id, None, "send.cancelled", row.id)
            return
        row.status, message.status = "sending", "sending"
        row.attempts += 1
        row.next_attempt = now()  # Records attempt start for crash recovery.
    with session_factory.begin() as db:
        initial = db.get(Outbox, outbox_id)
        message, _ = lock_message(db, initial.org_id, initial.message_id)
        row = db.scalar(select(Outbox).where(Outbox.id == outbox_id).with_for_update().execution_options(populate_existing=True))
        if row.status != "sending":
            return
        try:
            draft, message, conv, account = validate_delivery(db, row)
            # Locks remain held through bounded delivery; editing/role changes cannot race this check.
            provider = provider_factory(account)
            if row.template:
                from .templates import matches_template
                if not matches_template(provider.approved_templates(), row.template):
                    raise ProviderFailure("approved_template_changed")
            provider_id = provider.send(row.recipient, draft.text, row.idempotency_key, metadata=message.metadata_, template=row.template)
            if not provider_id:
                raise ProviderFailure("delivery_id_missing", ambiguous=True)
        except HTTPException:
            row.status, row.error, message.status = "cancelled", "authorization_or_policy_changed", "awaiting_approval"
            audit(db, row.org_id, None, "send.cancelled", row.id)
            return
        except ProviderFailure as exc:
            row.error = exc.code
            if exc.ambiguous:
                row.status, message.status = "unknown", "unknown"
            elif exc.retryable and row.attempts < 5:
                row.status, message.status = "queued", "queued"
                row.next_attempt = now() + timedelta(seconds=min(3600, 30 * 2 ** (row.attempts - 1)))
            else:
                row.status, message.status = "failed", "failed"
            audit(db, row.org_id, None, "send." + row.status, row.id, attempt=row.attempts)
            return
        row.status, row.provider_id, row.error = "sent", str(provider_id), None
        draft.status, message.status, message.sent_at = "sent", "sent", now()
        audit(db, row.org_id, None, "send.sent", row.id, attempt=row.attempts)


def recover_uncertain(db):
    stale = list(db.scalars(select(Outbox).where(Outbox.status == "sending", Outbox.next_attempt < now()-timedelta(minutes=5))))
    for initial in stale:
        message, _ = lock_message(db, initial.org_id, initial.message_id)
        row = db.scalar(select(Outbox).where(Outbox.id == initial.id).with_for_update().execution_options(populate_existing=True))
        if row.status == "sending":
            row.status, message.status, row.error = "unknown", "unknown", "worker_interrupted_during_delivery"
            audit(db, row.org_id, None, "send.unknown", row.id)
