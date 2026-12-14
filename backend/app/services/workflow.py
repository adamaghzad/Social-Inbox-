import hashlib
from datetime import timedelta
from fastapi import HTTPException
from sqlalchemy import select
from cryptography.fernet import Fernet
from ..models import (Message, Conversation, Account, Contact, Attachment, Draft, Approval,
                      Membership, User, Outbox, RiskRule, AuditLog, Organization, KnowledgeDocument, ListEntry, Feedback, now, utc)
from ..security import audit, scoped, ROLES, encrypt, decrypt
from .engine import hard_risk, risk_level, commitments, service_window, SLA_MINUTES, VALIDATOR_RANK, spam_check
from .intelligence import generate_reply


def conflict(message):
    raise HTTPException(409, message)


def lock_message(db, org_id, message_id):
    initial = scoped(db, Message, message_id, org_id)
    conversation = scoped(db, Conversation, initial.conversation_id, org_id, lock=True)
    message = scoped(db, Message, message_id, org_id, lock=True)
    return message, conversation


def rule_definitions(db, org_id):
    return [{"kind": r.kind, "terms": r.terms, "minimum": r.minimum, "enabled": r.enabled, "condition": r.condition}
            for r in db.scalars(select(RiskRule).where(RiskRule.org_id == org_id))]


def recompute_risk(db, message, conversation, draft_text="", ai_risk=0):
    rules = rule_definitions(db, message.org_id)
    contact = scoped(db, Contact, conversation.contact_id, message.org_id)
    context = {"vip": contact.vip}
    inbound_risk, reasons = hard_risk(message.text, rules, context)
    draft_risk, draft_reasons = hard_risk(draft_text, rules, context)
    category_risk = max((label.get("risk", 0) for label in message.labels), default=0)
    message.risk = risk_level(message.risk, conversation.risk, inbound_risk, draft_risk, category_risk, ai_risk)
    conversation.risk = message.risk
    message.reasons = list(dict.fromkeys(message.reasons + reasons + draft_reasons))
    org = db.get(Organization, message.org_id)
    minutes = org.settings.get("sla_minutes", SLA_MINUTES)
    deadline = utc(message.received_at) + timedelta(minutes=minutes[message.risk])
    message.due_at = min(utc(message.due_at), deadline) if message.due_at else deadline
    return message.risk


def reply_guard(db, message):
    if message.spam_verdict != "legitimate":
        conflict("Réponse interdite : spam, quarantaine ou analyse en attente")
    files = list(db.scalars(select(Attachment).where(Attachment.org_id == message.org_id, Attachment.message_id == message.id)))
    if any(a.av_status != "clean" for a in files):
        conflict("Pièce jointe non sécurisée")
    blocked = list(db.scalars(select(ListEntry.value).where(ListEntry.org_id == message.org_id, ListEntry.kind == "block")))
    allowed = list(db.scalars(select(ListEntry.value).where(ListEntry.org_id == message.org_id, ListEntry.kind == "allow")))
    feedback = list(db.scalars(select(Feedback).where(Feedback.org_id == message.org_id, Feedback.message_id == message.id, Feedback.kind == "spam")))
    if any(row.data.get("action") == "legit" for row in feedback):
        allowed.append(message.sender)
    text = message.text + "\n" + "\n".join(attachment.extracted_text or "" for attachment in files)
    if not spam_check(text, message.sender, message.metadata_, blocked, allowed).reply_allowed:
        conflict("Les règles anti-spam actuelles interdisent cette réponse")
    if message.status in {"sent", "delivered", "sending", "unknown", "erased"}:
        conflict("Message envoyé ou livraison en cours de réconciliation")


def latest_draft(db, org_id, message_id):
    return db.scalar(select(Draft).where(Draft.org_id == org_id, Draft.message_id == message_id).order_by(Draft.version.desc()).limit(1))


def sources_allowed(db, draft, role, lock=False):
    for source in draft.sources:
        query = select(KnowledgeDocument).where(KnowledgeDocument.id == source["document_id"], KnowledgeDocument.org_id == draft.org_id)
        if lock:
            query = query.with_for_update().execution_options(populate_existing=True)
        document = db.scalar(query)
        if not document or not document.approved or document.version != source["version"] or role not in document.roles:
            return False
    return True


def create_draft(db, org_id, message_id, actor_id, role, text=None, instruction="", ai=None):
    message, conv = lock_message(db, org_id, message_id)
    reply_guard(db, message)
    recompute_risk(db, message, conv)
    if message.risk >= 2 and ROLES[role] < 2:
        raise HTTPException(403, "Rédaction sensible réservée aux agents senior")
    if text is None:
        if message.risk == 3:
            conflict("Message critique : rédaction manuelle par un agent senior ou administrateur")
        if ai is None:
            conflict("Modèle indisponible")
        result, sources = generate_reply(db, message, "agent" if actor_id is None else role, instruction, ai)
        text, missing, confidence = result.text, result.missing_information, result.confidence
        language = result.language
    else:
        text = text.strip()
        if not text or len(text) > 12000:
            raise HTTPException(422, "Brouillon vide ou trop long")
        sources, missing, confidence, language = [], [], 0.0, message.language
    previous = latest_draft(db, org_id, message.id)
    if previous:
        previous.status = "superseded"
    pending = db.scalar(select(Outbox).where(Outbox.org_id == org_id, Outbox.message_id == message.id).with_for_update())
    if pending:
        pending.status = "cancelled"
    draft = Draft(org_id=org_id, message_id=message.id, version=previous.version + 1 if previous else 1,
                  text=text, sources=sources, missing=missing, commitments=commitments(text), confidence=confidence,
                  language=language, author_id=actor_id)
    db.add(draft)
    db.flush()
    recompute_risk(db, message, conv, text)
    message.status = "awaiting_approval"
    audit(db, org_id, actor_id, "draft.created", draft.id, version=draft.version, risk=message.risk, previous=previous.id if previous else None)
    return draft


def locked_draft(db, org_id, draft_id, version):
    initial = scoped(db, Draft, draft_id, org_id)
    message, conv = lock_message(db, org_id, initial.message_id)
    draft = scoped(db, Draft, draft_id, org_id, lock=True)
    latest = latest_draft(db, org_id, message.id)
    if draft.version != version or latest.id != draft.id or draft.status in {"rejected", "superseded", "sent"}:
        conflict("Version du brouillon périmée")
    return draft, message, conv


def approvals_for(db, draft, risk):
    rows = list(db.scalars(select(Approval).where(Approval.org_id == draft.org_id, Approval.draft_id == draft.id,
                       Approval.version == draft.version).order_by(Approval.position)))
    valid = []
    for approval in rows:
        member = db.scalar(select(Membership).where(Membership.org_id == draft.org_id, Membership.user_id == approval.user_id).with_for_update().execution_options(populate_existing=True))
        user = db.scalar(select(User).where(User.id == approval.user_id).with_for_update().execution_options(populate_existing=True))
        if not member or not member.active or not user or not user.active:
            continue
        if approval.risk < risk or approval.text_hash != hashlib.sha256(draft.text.encode()).hexdigest():
            continue
        if ROLES.get(member.role, 0) < VALIDATOR_RANK[risk]:
            continue
        if risk == 3 and approval.position == 2 and member.role != "admin":
            continue
        valid.append(approval)
    return valid


def approved(db, draft, risk):
    approvals = approvals_for(db, draft, risk)
    if risk < 3:
        return bool(approvals)
    first = next((a for a in approvals if a.position == 1), None)
    second = next((a for a in approvals if a.position == 2), None)
    return bool(first and second and first.user_id != second.user_id and second.role == "admin")


def approve_draft(db, principal, draft_id, version):
    draft, message, conv = locked_draft(db, principal.org_id, draft_id, version)
    reply_guard(db, message)
    if draft.template:
        validate_draft_template(db, draft, message)
    if draft.missing:
        conflict("Information manquante : complétez et révisez le brouillon avant validation")
    if not sources_allowed(db, draft, principal.role, lock=True):
        raise HTTPException(403, "Sources révoquées ou accès restreint : révisez le brouillon")
    risk = recompute_risk(db, message, conv, draft.text)
    member = db.scalar(select(Membership).where(Membership.id == principal.membership.id).with_for_update().execution_options(populate_existing=True))
    if not member.active or ROLES.get(member.role, 0) < VALIDATOR_RANK[risk]:
        raise HTTPException(403, "Rôle insuffisant pour ce niveau de risque")
    existing = list(db.scalars(select(Approval).where(Approval.org_id == principal.org_id, Approval.draft_id == draft.id)))
    if any(a.user_id == principal.user.id for a in existing):
        conflict("Vous avez déjà validé cette version. Nouvelle version nécessaire si le risque a changé.")
    if existing and any(a.risk < risk for a in existing):
        conflict("Le risque a augmenté : révisez le brouillon pour renouveler les validations")
    position = len(existing) + 1
    if position > (2 if risk == 3 else 1):
        conflict("Brouillon déjà validé")
    if risk == 3 and position == 2 and member.role != "admin":
        raise HTTPException(403, "La seconde validation critique exige un administrateur distinct")
    content_key = message.metadata_.get("approval_key")
    if not content_key:
        content_key = encrypt(Fernet.generate_key().decode())
        message.metadata_ = {**message.metadata_, "approval_key": content_key}
    final_text = Fernet(decrypt(content_key).encode()).encrypt(draft.text.encode()).decode()
    db.add(Approval(org_id=principal.org_id, draft_id=draft.id, version=version, user_id=principal.user.id,
                    role=member.role, risk=risk, position=position, text_hash=hashlib.sha256(draft.text.encode()).hexdigest(), final_text=final_text))
    db.flush()
    draft.status = "approved" if approved(db, draft, risk) else "awaiting_second"
    message.status = draft.status
    audit(db, principal.org_id, principal.user.id, "draft.approved", draft.id, version=version, position=position, risk=risk)
    return draft


def validate_channel(account, conv, template=None):
    if not account.enabled:
        conflict("Canal désactivé")
    if account.channel in {"whatsapp", "facebook"} and not service_window(utc(conv.last_inbound_at), now()):
        if account.channel != "whatsapp" or not template:
            conflict("Fenêtre de 24 h expirée : modèle WhatsApp approuvé nécessaire")
        approved_templates = account.config.get("approved_templates", [])
        from .templates import matches_template
        if not matches_template(approved_templates, template):
            conflict("Modèle non approuvé ou différent du texte validé")
    if template and account.channel != "whatsapp":
        conflict("Modèle non compatible avec le canal")


def request_send(db, principal, draft_id, version, template=None):
    draft, message, conv = locked_draft(db, principal.org_id, draft_id, version)
    if draft.template:
        if template is not None and template != draft.template:
            conflict("Paramètres du modèle différents de la version validée")
        template = draft.template
    reply_guard(db, message)
    risk = recompute_risk(db, message, conv, draft.text)
    if ROLES[principal.role] < VALIDATOR_RANK[risk] or not approved(db, draft, risk):
        raise HTTPException(403, "Validations conformes requises avant envoi")
    if not sources_allowed(db, draft, principal.role, lock=True):
        raise HTTPException(403, "Sources révoquées ou accès restreint")
    account = scoped(db, Account, message.account_id, principal.org_id, lock=True)
    validate_channel(account, conv, template)
    if template and template.get("text") != draft.text:
        conflict("Le contenu du modèle doit correspondre exactement au brouillon validé")
    contact = scoped(db, Contact, conv.contact_id, principal.org_id)
    if contact.external_id != message.sender:
        conflict("Le destinataire a changé")
    existing = db.scalar(select(Outbox).where(Outbox.org_id == principal.org_id, Outbox.message_id == message.id).with_for_update())
    if existing and existing.status in {"queued", "sending", "unknown", "sent", "delivered"}:
        return existing
    row = existing or Outbox(org_id=principal.org_id, message_id=message.id)
    row.draft_id, row.version = draft.id, version
    row.requested_by, row.recipient = principal.user.id, contact.external_id
    row.idempotency_key = hashlib.sha256(f"{principal.org_id}:{draft.id}:{version}".encode()).hexdigest()
    row.status, row.template, row.next_attempt, row.attempts = "queued", template, now(), 0
    db.add(row)
    db.flush()
    message.status = "queued"
    audit(db, principal.org_id, principal.user.id, "send.queued", row.id, version=version)
    return row


def validate_draft_template(db, draft, message):
    from .templates import matches_template
    account = scoped(db, Account, message.account_id, draft.org_id, lock=True)
    if draft.template.get("text") != draft.text or not matches_template(account.config.get("approved_templates", []), draft.template):
        conflict("Modèle ou paramètres modifiés : préparez une nouvelle version")


def create_template_draft(db, principal, message_id, name, language, parameters):
    from .templates import render_template
    message, _ = lock_message(db, principal.org_id, message_id)
    account = scoped(db, Account, message.account_id, principal.org_id, lock=True)
    definition = next((value for value in account.config.get("approved_templates", [])
                       if value["name"] == name and value["language"] == language), None)
    if account.channel != "whatsapp" or not definition:
        conflict("Modèle WhatsApp approuvé introuvable")
    try:
        template = render_template(definition, parameters)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    draft = create_draft(db, principal.org_id, message_id, principal.user.id, principal.role, text=template["text"])
    draft.template = template
    return draft


def validate_delivery(db, row):
    draft, message, conv = locked_draft(db, row.org_id, row.draft_id, row.version)
    if draft.template and row.template != draft.template:
        conflict("Paramètres du modèle modifiés après validation")
    # 'sending' belongs to this delivery attempt; all other guards still apply.
    original = message.status
    if original == "sending":
        message.status = "queued"
    try:
        reply_guard(db, message)
    finally:
        message.status = original
    risk = recompute_risk(db, message, conv, draft.text)
    requester = db.scalar(select(Membership).where(Membership.org_id == row.org_id, Membership.user_id == row.requested_by).with_for_update().execution_options(populate_existing=True))
    requester_user = db.scalar(select(User).where(User.id == row.requested_by).with_for_update().execution_options(populate_existing=True))
    if not requester or not requester.active or not requester_user or not requester_user.active or ROLES.get(requester.role, 0) < VALIDATOR_RANK[risk]:
        raise HTTPException(403, "Droits de l'émetteur révoqués")
    if not approved(db, draft, risk):
        raise HTTPException(403, "Validations révoquées ou périmées")
    if not sources_allowed(db, draft, requester.role, lock=True):
        raise HTTPException(403, "Sources révoquées ou accès restreint")
    account = scoped(db, Account, message.account_id, row.org_id, lock=True)
    contact = scoped(db, Contact, conv.contact_id, row.org_id, lock=True)
    if row.recipient != contact.external_id or row.recipient != message.sender:
        conflict("Destinataire modifié")
    validate_channel(account, conv, row.template)
    if row.template and row.template.get("text") != draft.text:
        conflict("Contenu du modèle modifié")
    return draft, message, conv, account


def reject_or_escalate(db, principal, message_id, action):
    message, conv = lock_message(db, principal.org_id, message_id)
    reply_guard(db, message)
    pending = db.scalar(select(Outbox).where(Outbox.org_id == principal.org_id, Outbox.message_id == message.id).with_for_update())
    if pending:
        pending.status = "cancelled"
    draft = latest_draft(db, principal.org_id, message.id)
    if action == "reject" and draft:
        draft.status = "rejected"
    message.status = "rejected" if action == "reject" else "escalated"
    if action == "escalate":
        conv.risk = message.risk = max(2, conv.risk, message.risk)
        recompute_risk(db, message, conv)
    audit(db, principal.org_id, principal.user.id, "message." + action, message.id)
    return message


def sweep_sla(db):
    messages = list(db.scalars(select(Message).where(Message.due_at <= now(), Message.status.not_in(["sent", "delivered", "rejected", "spam", "quarantine"]))))
    for initial in messages:
        message, conv = lock_message(db, initial.org_id, initial.id)
        if message.spam_verdict != "legitimate":
            continue
        exists = db.scalar(select(AuditLog.id).where(AuditLog.org_id == message.org_id, AuditLog.resource_id == message.id, AuditLog.action == "sla.breached"))
        if not exists:
            message.status = "escalated"
            audit(db, message.org_id, None, "sla.breached", message.id, risk=message.risk)
