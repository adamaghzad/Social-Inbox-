import hashlib
from datetime import timedelta
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..models import (Message, Conversation, Contact, Attachment, Account, Job, ListEntry, Analysis, Category, Membership, now, utc)
from ..security import audit
from ..providers.ai import AIUnavailable
from ..providers.channels import telegram_messages, meta_messages, ProviderFailure
from ..providers.files import FileFailure, detected_type, safe_filename
from .engine import spam_check, priority, hard_risk
from .intelligence import classify
from .workflow import recompute_risk, create_draft, lock_message
from .documents import extract_candidate, extract_invoice


def ingest(db, account, incoming):
    # Check canonical IDs before creating contacts, including replays of erased Telegram data.
    provider_id = incoming.provider_id if account.channel != "telegram" else incoming.thread_id + ":" + incoming.provider_id
    existing = db.scalar(select(Message).where(Message.org_id == account.org_id, Message.account_id == account.id, Message.provider_id == provider_id))
    if existing:
        return existing, False
    # Account-level serialization also protects first contact/thread creation races.
    db.refresh(account, with_for_update=True)
    existing = db.scalar(select(Message).where(Message.org_id == account.org_id, Message.account_id == account.id, Message.provider_id == provider_id))
    if existing:
        return existing, False
    contact = db.scalar(select(Contact).where(Contact.org_id == account.org_id, Contact.account_id == account.id, Contact.external_id == incoming.sender))
    if not contact:
        contact = Contact(org_id=account.org_id, account_id=account.id, external_id=incoming.sender, name=incoming.name[:200])
        db.add(contact)
        db.flush()
    thread = incoming.thread_id
    conv = db.scalar(select(Conversation).where(Conversation.org_id == account.org_id, Conversation.account_id == account.id, Conversation.thread_id == thread).with_for_update())
    if conv and conv.contact_id != contact.id:
        # Gmail multi-party threads cannot silently redirect a reply to another sender.
        thread = thread + ":" + contact.id
        conv = db.scalar(select(Conversation).where(Conversation.org_id == account.org_id, Conversation.account_id == account.id, Conversation.thread_id == thread).with_for_update())
    if not conv:
        conv = Conversation(org_id=account.org_id, account_id=account.id, contact_id=contact.id, thread_id=thread, last_inbound_at=incoming.received_at)
        db.add(conv)
        db.flush()
    conv.last_inbound_at = max(utc(conv.last_inbound_at), utc(incoming.received_at))
    message = Message(org_id=account.org_id, account_id=account.id, conversation_id=conv.id,
                      provider_id=provider_id, sender=incoming.sender[:254], sender_name=incoming.name[:200],
                      text=incoming.text[:100000], metadata_={**incoming.metadata, "thread_id": incoming.thread_id}, received_at=incoming.received_at)
    db.add(message)
    db.flush()
    for reference in incoming.attachments:
        db.add(Attachment(org_id=account.org_id, message_id=message.id, filename=safe_filename(reference.get("filename", "attachment")),
                          mime=reference.get("mime", "application/octet-stream"), provider_ref=reference))
    recompute_risk(db, message, conv)
    db.add(Job(org_id=account.org_id, kind="process", params={"message_id": message.id}))
    audit(db, account.org_id, None, "message.received", message.id, risk=message.risk)
    if message.risk == 3:
        audit(db, account.org_id, None, "risk.alert", message.id, risk=message.risk)
    return message, True


def delivery_receipts(db, account, payload):
    from ..models import Outbox, Draft
    if account.channel == "facebook":
        for entry in payload.get("entry", []):
            if str(entry.get("id")) != account.external_id:
                continue
            for event in entry.get("messaging", []):
                echo = event.get("message", {})
                rows = []
                if echo.get("is_echo") and echo.get("metadata"):
                    row = db.scalar(select(Outbox).where(Outbox.org_id == account.org_id, Outbox.idempotency_key == echo["metadata"]))
                    if row and str(event.get("recipient", {}).get("id")) == row.recipient:
                        rows.append((row, echo.get("mid"), "sent"))
                for identity in event.get("delivery", {}).get("mids", []):
                    row = db.scalar(select(Outbox).where(Outbox.org_id == account.org_id, Outbox.provider_id == identity))
                    if row:
                        rows.append((row, identity, "delivered"))
                for initial, identity, status in rows:
                    message, _ = lock_message(db, account.org_id, initial.message_id)
                    row = db.scalar(select(Outbox).where(Outbox.id == initial.id).with_for_update().execution_options(populate_existing=True))
                    if message.account_id != account.id or row.status not in {"sending", "unknown", "sent", "delivered"}:
                        continue
                    if row.status == "delivered" and status == "sent":
                        continue
                    row.provider_id, row.status = identity, status
                    message.status, message.sent_at = status, message.sent_at or now()
                    db.get(Draft, row.draft_id).status = "sent"
                    audit(db, account.org_id, None, "delivery.receipt", row.id, state=status)
        return
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            if str(value.get("metadata", {}).get("phone_number_id")) != account.external_id:
                continue
            for receipt in value.get("statuses", []):
                key, identity = receipt.get("biz_opaque_callback_data"), receipt.get("id")
                query = select(Outbox).where(Outbox.org_id == account.org_id)
                query = query.where(Outbox.idempotency_key == key) if key else query.where(Outbox.provider_id == identity)
                initial = db.scalar(query)
                if not initial:
                    continue
                message, conv = lock_message(db, account.org_id, initial.message_id)
                row = db.scalar(select(Outbox).where(Outbox.id == initial.id).with_for_update().execution_options(populate_existing=True))
                if message.account_id != account.id or receipt.get("recipient_id") != row.recipient:
                    continue
                if receipt.get("status") in {"sent", "delivered", "read"} and row.status in {"sending", "unknown", "sent", "delivered"}:
                    if row.status == "delivered" and receipt["status"] == "sent":
                        continue
                    row.provider_id = identity
                    row.status = "delivered" if receipt["status"] in {"delivered", "read"} else "sent"
                    message.status, message.sent_at = row.status, message.sent_at or now()
                    draft = db.get(Draft, row.draft_id)
                    draft.status = "sent"
                    audit(db, account.org_id, None, "delivery.receipt", row.id, state=row.status)


def process_message(db, org_id, message_id, ai, provider_factory, scanner, storage, extractor):
    message, conv = lock_message(db, org_id, message_id)
    if message.status in {"sent", "delivered", "queued", "sending", "unknown", "erased"}:
        return
    message.processing_error = None
    account = db.get(Account, message.account_id)
    provider = provider_factory(account)
    attachments = list(db.scalars(select(Attachment).where(Attachment.org_id == org_id, Attachment.message_id == message.id)))
    for attachment in attachments:
        if attachment.av_status in {"infected", "blocked"}:
            continue
        if attachment.av_status == "clean" and attachment.object_key and not attachment.error:
            continue
        try:
            content = provider.download(attachment.provider_ref)
            attachment.sha256 = hashlib.sha256(content).hexdigest()
            attachment.size = len(content)
            # Antivirus runs on every downloaded byte stream, including unsupported types.
            verdict = scanner.scan(content)
            attachment.av_status = verdict
            if verdict != "clean":
                continue
            attachment.mime = detected_type(content, attachment.filename)
            key = f"{org_id}/{message.id}/{attachment.id}/{attachment.sha256}"
            storage.put(key, content, attachment.mime)
            attachment.object_key = key
            attachment.error = None
            try:
                attachment.extracted_text, attachment.provenance = extractor.extract(content, attachment.mime)
            except FileFailure as exc:
                attachment.error = str(exc)
        except (FileFailure, ProviderFailure, ValueError) as exc:
            attachment.av_status = "blocked" if str(exc) in {"executable_or_unsupported_archive", "unsupported_file_signature", "unsafe_office_document", "document_expansion_limit"} else "error"
            attachment.error = str(exc)[:100]
    blocked = list(db.scalars(select(ListEntry.value).where(ListEntry.org_id == org_id, ListEntry.kind == "block")))
    allowed = list(db.scalars(select(ListEntry.value).where(ListEntry.org_id == org_id, ListEntry.kind == "allow")))
    combined = message.text + "\n" + "\n".join(a.extracted_text or "" for a in attachments if a.av_status == "clean")
    unsafe = any(a.av_status != "clean" for a in attachments)
    result = spam_check(combined, message.sender, message.metadata_, blocked, allowed, unsafe=unsafe)
    probability = None
    if result.reply_allowed:
        from .spam_model import predict_spam
        probability = predict_spam(combined)
        if probability is not None:
            result = spam_check(combined, message.sender, message.metadata_, blocked, allowed, ml_score=probability)
    # Only compare in shadow mode: external results never authorize a reply.
    # Minimize metadata and never include content, addresses or list entries in audit.
    from ..providers.spam_shadow import compare_spam
    spam_shadow = compare_spam(combined, message.sender, message.metadata_, blocked, allowed, unsafe, probability, result)
    if spam_shadow not in {"disabled", "matched"}:
        audit(db, org_id, None, "spam.shadow_" + spam_shadow, message.id)
    message.spam_verdict, message.spam_score = result.verdict, result.score
    message.reasons = list(result.reasons)
    if not result.reply_allowed:
        message.status = "quarantine" if result.verdict == "quarantine" else "spam"
        audit(db, org_id, None, "message.filtered", message.id, verdict=result.verdict, spam_shadow=spam_shadow)
        retry_needed = any(attachment.av_status == "error" for attachment in attachments)
        if retry_needed:
            message.processing_error = "attachment_processing_retry_pending"
        return retry_needed
    try:
        message.labels, ai_risk, message.language, reasons = classify(db, org_id, combined, ai)
        message.category_revision += 1
        message.reasons += reasons
        recompute_risk(db, message, conv, ai_risk=ai_risk)
        db.add(Analysis(org_id=org_id, message_id=message.id, model="bge-m3+ollama", result={"labels": message.labels, "risk": message.risk, "language": message.language}))
    except AIUnavailable as exc:
        message.processing_error = str(exc)
        # Uncertainty increases the floor to medium; receiving and manual work continue.
        recompute_risk(db, message, conv, ai_risk=1)
    contact = db.get(Contact, conv.contact_id)
    message.priority = priority(message.risk * 100 / 3, max((l["score"]*100 for l in message.labels), default=0), 100 if contact.vip else 0, 100)
    message.status = "escalated" if message.risk == 3 else "awaiting_approval"
    matched = list(db.scalars(select(Category).where(Category.org_id == org_id, Category.id.in_([label["id"] for label in message.labels if label.get("verdict") == "sure"]))))
    for category in matched:
        actions = category.definition.get("actions", {})
        if actions.get("assign") and category.definition.get("assignee_id"):
            member = db.scalar(select(Membership).where(Membership.org_id == org_id, Membership.user_id == category.definition["assignee_id"], Membership.active.is_(True), Membership.role != "reader"))
            if member:
                conv.assigned_to = member.user_id
        if actions.get("notify"):
            audit(db, org_id, None, "category.notification", message.id, category_id=category.id)
    if message.risk >= 2:
        audit(db, org_id, None, "risk.alert", message.id, risk=message.risk)
    for attachment in attachments:
        if attachment.av_status != "clean" or not attachment.extracted_text:
            continue
        text = attachment.extracted_text.casefold()
        if any(category.definition.get("actions", {}).get("extract") for category in matched) and any(word in text for word in ("curriculum", "competences", "compétences", "education", "formation")):
            try:
                extract_candidate(db, message, attachment, ai)
            except AIUnavailable:
                attachment.error = "cv_extraction_unavailable"
        if "facture" in text or "invoice" in text:
            extract_invoice(db, message, attachment)
    extraction_failed = any(attachment.error for attachment in attachments)
    if extraction_failed:
        message.processing_error = "document_extraction_requires_manual_review"
        recompute_risk(db, message, conv, ai_risk=2)
    if message.risk < 3 and not extraction_failed and any(category.definition.get("actions", {}).get("draft") for category in matched):
        try:
            create_draft(db, org_id, message.id, None, "agent" if message.risk < 2 else "senior", ai=ai)
        except AIUnavailable as exc:
            message.processing_error = str(exc)
    # Optional shadow comparison cannot lower or change the authoritative risk.
    # No message text, rule contents or service credentials enter audit records.
    from ..providers.risk_shadow import compare_risk
    from .workflow import rule_definitions
    risk_shadow = compare_risk(message.text, rule_definitions(db, org_id), contact.vip)
    if risk_shadow not in {"disabled", "matched"}:
        audit(db, org_id, None, "risk.shadow_" + risk_shadow, message.id)
    audit(db, org_id, None, "message.analyzed", message.id, risk=message.risk, spam_shadow=spam_shadow, risk_shadow=risk_shadow)
