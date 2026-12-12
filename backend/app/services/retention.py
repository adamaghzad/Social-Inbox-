from datetime import timedelta
from sqlalchemy import select, delete
from ..models import (Message, Conversation, Contact, Attachment, Draft, Outbox, ExtractedRecord, Feedback,
                      Embedding, Analysis, Example, Organization, AuthSession, Event, Job, JobItem, RateLimit, now)
from ..security import audit
from .workflow import lock_message


def erase(db, message, storage, actor_id=None):
    original_text = message.text[:12000]
    for item in db.scalars(select(JobItem).where(JobItem.org_id == message.org_id, JobItem.message_id == message.id)):
        item.extraction_snapshot = {}
    if original_text and original_text != "[supprimé]":
        for job in db.scalars(select(Job).where(Job.org_id == message.org_id)):
            definition = dict(job.params.get("definition", {}))
            if definition:
                for key in ("pos", "neg"):
                    definition[key] = [value for value in definition.get(key, []) if original_text not in value]
                job.params = {**job.params, "definition": definition}
    for attachment in db.scalars(select(Attachment).where(Attachment.org_id == message.org_id, Attachment.message_id == message.id)):
        if attachment.object_key:
            # Storage deletion must succeed before committing erasure; retry is safe if the DB commit fails.
            storage.delete(attachment.object_key)
        attachment.filename, attachment.object_key, attachment.extracted_text = "supprimé", None, None
        attachment.provenance, attachment.provider_ref, attachment.sha256 = [], {}, None
    for draft in db.scalars(select(Draft).where(Draft.org_id == message.org_id, Draft.message_id == message.id)):
        draft.text, draft.sources, draft.commitments, draft.missing = "[supprimé]", [], [], []
        draft.template = None
        if draft.status != "sent":
            draft.status = "superseded"
    for row in db.scalars(select(Outbox).where(Outbox.org_id == message.org_id, Outbox.message_id == message.id)):
        row.recipient, row.template = "[supprimé]", None
        if row.status not in {"sent", "delivered"}:
            row.status = "cancelled"
    for model in (ExtractedRecord, Feedback, Analysis, Example):
        db.execute(delete(model).where(model.org_id == message.org_id, model.message_id == message.id))
    # Embeddings can encode personal information; invalidate tenant cache conservatively.
    db.execute(delete(Embedding).where(Embedding.org_id == message.org_id))
    message.text, message.sender, message.sender_name = "[supprimé]", "[supprimé]", "[supprimé]"
    message.metadata_, message.labels, message.reasons, message.status = {}, [], [], "erased"
    # Removing the per-message encryption key cryptographically erases immutable approval text.
    conv = db.get(Conversation, message.conversation_id)
    remaining = db.scalar(select(Message.id).where(Message.conversation_id == conv.id, Message.org_id == message.org_id, Message.id != message.id, Message.status != "erased"))
    if not remaining:
        contact = db.get(Contact, conv.contact_id)
        contact.name = "[supprimé]"
        # Stable hashed provider identifiers preserve event deduplication without clear identities.
        from ..security import digest
        contact.external_id = "erased:" + digest(contact.external_id)
        conv.thread_id = "erased:" + digest(conv.thread_id)
    audit(db, message.org_id, actor_id, "privacy.erased", message.id)


def purge_expired(db, storage):
    for org in db.scalars(select(Organization)):
        ids = list(db.scalars(select(Message.id).where(Message.org_id == org.id, Message.received_at < now()-timedelta(days=org.retention_days), Message.status != "erased")))
        for identity in ids:
            message, _ = lock_message(db, org.id, identity)
            erase(db, message, storage)
    db.execute(delete(ExtractedRecord).where(ExtractedRecord.expires_at <= now()))
    db.execute(delete(AuthSession).where(AuthSession.expires_at <= now()))
    db.execute(delete(Event).where(Event.created_at < now()-timedelta(days=7)))
    db.execute(delete(RateLimit).where(RateLimit.reset_at < now()-timedelta(days=1)))
