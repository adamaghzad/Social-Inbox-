import io
import re
import time
from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File
from fastapi.responses import Response
from sqlalchemy import select, delete, func, case
from openpyxl import Workbook
from ..db import get_db
from ..models import (Organization, User, Membership, AuthSession, Account, Conversation, Category, CategoryVersion, Example,
                      RiskRule, Message, Draft, Attachment, Job, JobItem, ListEntry, ExtractedRecord,
                      KnowledgeDocument, KnowledgeChunk, AuditLog, Feedback, Outbox, CategorySuggestion, Event, Notification, now)
from ..security import current, require, scoped, audit, encrypt, passwords, throttle
from ..providers.ai import get_ai
from ..providers.channels import get_provider, ProviderFailure
from ..providers.files import get_storage, get_scanner, get_extractor, detected_type, safe_filename
from ..services import workflow
from ..services.jobs import create_reclassification, review_items, apply_job, cancel_or_rollback
from ..services.intelligence import classify
from ..services.engine import RISK_NAMES, SLA_MINUTES, spam_check, hard_risk
from ..services.queries import category_predicate
from .schemas import (CategoryInput, DraftInput, Version, SendInput, RuleInput, Toggle, ListInput, SpamAction,
                      BatchReview, AccountInput, UserInput, RoleInput, CandidateStatus, KnowledgeInput,
                      RiskCorrection, PolicyInput, ReconcileInput, TemplateDraftInput)
from .presenters import message_view, category_view, candidate_view, statistics, CHANNELS

router = APIRouter()
agent = require("agent")
senior = require("senior")
admin = require("admin")


@router.get("/messages", tags=["messages"])
def messages(q: str = "", channel: str | None = None, risk: int | None = None, category: str | None = None,
             offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200), status: str | None = None, p=Depends(agent), db=Depends(get_db, scope="function")):
    effective_risk = case((Conversation.risk > Message.risk, Conversation.risk), else_=Message.risk)
    query = select(Message).join(Account, Account.id == Message.account_id).join(Conversation, Conversation.id == Message.conversation_id).where(Message.org_id == p.org_id, Message.spam_verdict.in_(["pending", "legitimate"]), Message.status != "erased")
    if q:
        pattern = "%" + q[:200].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        query = query.where(Message.text.ilike(pattern, escape="\\") | Message.sender_name.ilike(pattern, escape="\\") | Message.sender.ilike(pattern, escape="\\"))
    if channel:
        query = query.where(Account.channel == channel)
    if risk is not None:
        query = query.where(effective_risk == risk)
    if status == "pending":
        query = query.where(Message.status.not_in(["sent", "delivered", "rejected", "spam", "quarantine", "erased"]))
    if category:
        query = query.where(category_predicate(db, category))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(query.order_by(effective_risk.desc(), Message.due_at, Message.priority.desc(), Message.received_at.desc(), Message.id).offset(offset).limit(limit))
    return {"items": [message_view(db, m, p.role) for m in rows], "total": total, "offset": offset, "limit": limit}


@router.get("/messages/{message_id}", tags=["messages"])
def message(message_id: str, p=Depends(agent), db=Depends(get_db, scope="function")):
    return message_view(db, scoped(db, Message, message_id, p.org_id), p.role)


@router.get("/conversations/{conversation_id}/messages", tags=["messages"])
def conversation_history(conversation_id: str, limit: int = Query(20, ge=1, le=100), p=Depends(agent), db=Depends(get_db, scope="function")):
    scoped(db, Conversation, conversation_id, p.org_id)
    rows = list(db.scalars(select(Message).where(Message.org_id == p.org_id, Message.conversation_id == conversation_id,
        Message.spam_verdict.in_(["pending", "legitimate"]), Message.status != "erased").order_by(Message.received_at.desc(), Message.id).limit(limit)))
    return [message_view(db, row, p.role) for row in reversed(rows)]


@router.post("/messages/{message_id}/drafts", tags=["drafts"], status_code=201)
def draft_create(message_id: str, data: DraftInput, p=Depends(agent), db=Depends(get_db, scope="function"), ai=Depends(get_ai)):
    draft = workflow.create_draft(db, p.org_id, message_id, p.user.id, p.role, text=data.text, instruction=data.instruction, ai=ai)
    return {"id": draft.id, "version": draft.version, "message": message_view(db, db.get(Message, message_id), p.role)}


@router.put("/drafts/{draft_id}", tags=["drafts"])
def draft_edit(draft_id: str, data: DraftInput, version: int, p=Depends(agent), db=Depends(get_db, scope="function"), ai=Depends(get_ai)):
    old, message, _ = workflow.locked_draft(db, p.org_id, draft_id, version)
    new = workflow.create_draft(db, p.org_id, message.id, p.user.id, p.role, data.text, data.instruction, ai)
    return {"id": new.id, "version": new.version, "message": message_view(db, message, p.role)}


@router.post("/messages/{message_id}/template-drafts", tags=["drafts"], status_code=201)
def template_draft(message_id: str, data: TemplateDraftInput, p=Depends(agent), db=Depends(get_db, scope="function")):
    draft = workflow.create_template_draft(db, p, message_id, data.name, data.language, data.parameters)
    return {"id": draft.id, "version": draft.version, "message": message_view(db, db.get(Message, message_id), p.role)}


@router.post("/drafts/{draft_id}/approve", tags=["drafts"])
def approve(draft_id: str, data: Version, p=Depends(agent), db=Depends(get_db, scope="function")):
    draft = workflow.approve_draft(db, p, draft_id, data.version)
    return {"id": draft.id, "status": draft.status, "message": message_view(db, db.get(Message, draft.message_id), p.role)}


@router.post("/drafts/{draft_id}/send", tags=["delivery"], status_code=202)
def send(draft_id: str, data: SendInput, p=Depends(agent), db=Depends(get_db, scope="function")):
    row = workflow.request_send(db, p, draft_id, data.version, data.template)
    return {"id": row.id, "status": row.status, "message": message_view(db, db.get(Message, row.message_id), p.role)}


@router.post("/messages/{message_id}/attachments", tags=["attachments"], status_code=201)
def upload_attachment(message_id: str, file: UploadFile = File(...), p=Depends(agent), db=Depends(get_db, scope="function"), scanner=Depends(get_scanner), storage=Depends(get_storage), extractor=Depends(get_extractor)):
    # This endpoint adds evidence to the inbound conversation, never bypasses the approved text workflow.
    import hashlib
    from ..config import settings
    from ..providers.files import FileFailure
    message, conv = workflow.lock_message(db, p.org_id, message_id)
    workflow.reply_guard(db, message)
    content = file.file.read(settings().max_attachment_bytes + 1)
    if not content or len(content) > settings().max_attachment_bytes:
        raise HTTPException(413, "Fichier vide ou trop volumineux")
    filename = safe_filename(file.filename or "attachment")
    status = scanner.scan(content)
    attachment = Attachment(org_id=p.org_id, message_id=message.id, filename=filename, mime="application/octet-stream", size=len(content),
                            sha256=hashlib.sha256(content).hexdigest(), av_status=status)
    db.add(attachment)
    db.flush()
    if status == "clean":
        try:
            attachment.mime = detected_type(content, filename)
            # Extract before storing: an unavailable extraction service leaves nothing behind.
            attachment.extracted_text, attachment.provenance = extractor.extract(content, attachment.mime)
            attachment.object_key = f"{p.org_id}/{message.id}/{attachment.id}/{attachment.sha256}"
            storage.put(attachment.object_key, content, attachment.mime)
        except FileFailure as exc:
            # An outage is not a property of the file: refuse the upload instead of quarantining the conversation.
            if str(exc) == "document_service_not_configured":
                raise HTTPException(503, "Service d'extraction non configuré : contactez un administrateur") from None
            if str(exc) == "document_service_unavailable":
                raise HTTPException(503, "Service d'extraction indisponible, réessayez plus tard") from None
            attachment.av_status, attachment.error = "blocked", str(exc)
    if attachment.av_status != "clean":
        message.spam_verdict, message.status = "quarantine", "quarantine"
    audit(db, p.org_id, p.user.id, "attachment.uploaded", attachment.id, antivirus=attachment.av_status)
    return {"id": attachment.id, "av_status": attachment.av_status}


@router.post("/messages/{message_id}/{action}", tags=["messages"])
def message_action(message_id: str, action: str, p=Depends(agent), db=Depends(get_db, scope="function")):
    if action == "assign":
        message, conv = workflow.lock_message(db, p.org_id, message_id)
        conv.assigned_to = p.user.id
        audit(db, p.org_id, p.user.id, "conversation.assigned", conv.id)
        return message_view(db, message, p.role)
    if action == "retry":
        if p.role not in {"senior", "admin"}:
            raise HTTPException(403, "Agent senior requis")
        message, conv = workflow.lock_message(db, p.org_id, message_id)
        if message.status in {"sent", "delivered", "sending", "queued", "unknown", "erased"}:
            raise HTTPException(409, "État incompatible avec une nouvelle analyse")
        db.add(Job(org_id=p.org_id, kind="process", params={"message_id": message.id}))
        audit(db, p.org_id, p.user.id, "message.retry_requested", message.id)
        return {"ok": True}
    if action not in {"reject", "escalate"}:
        raise HTTPException(404)
    return message_view(db, workflow.reject_or_escalate(db, p, message_id, action), p.role)


@router.post("/conversations/{conversation_id}/risk", tags=["risk"])
def correct_risk(conversation_id: str, data: RiskCorrection, p=Depends(admin), db=Depends(get_db, scope="function")):
    from ..models import Conversation, Contact
    conv = scoped(db, Conversation, conversation_id, p.org_id, lock=True)
    old = conv.risk
    # Hard rules remain mandatory, even for a manual correction.
    rows = list(db.scalars(select(Message).where(Message.org_id == p.org_id, Message.conversation_id == conv.id)))
    contact = scoped(db, Contact, conv.contact_id, p.org_id)
    minimum = max((hard_risk(m.text, workflow.rule_definitions(db, p.org_id), {"vip": contact.vip})[0] for m in rows), default=0)
    if data.level < minimum:
        raise HTTPException(409, "Une règle dure interdit cette baisse")
    conv.risk = data.level
    for m in rows:
        m.risk = data.level
        draft = workflow.latest_draft(db, p.org_id, m.id)
        if draft and draft.status not in {"sent", "superseded", "rejected"}:
            draft.status = "superseded"
    db.add(Feedback(org_id=p.org_id, message_id=rows[-1].id if rows else conv.id, user_id=p.user.id, kind="risk_correction", data={"reason": data.reason, "before": old, "after": data.level}))
    audit(db, p.org_id, p.user.id, "risk.corrected", conv.id, before=old, after=data.level)
    return {"risk": data.level}


@router.get("/attachments/{attachment_id}/url", tags=["attachments"])
def attachment_url(attachment_id: str, preview: bool = False, p=Depends(agent), db=Depends(get_db, scope="function"), storage=Depends(get_storage)):
    attachment = scoped(db, Attachment, attachment_id, p.org_id)
    if attachment.av_status != "clean" or not attachment.object_key:
        raise HTTPException(403, "Fichier non sécurisé")
    message = scoped(db, Message, attachment.message_id, p.org_id)
    if message.spam_verdict == "quarantine":
        raise HTTPException(403, "Fichier en quarantaine")
    if preview and attachment.mime not in {"application/pdf", "image/png", "image/jpeg", "image/gif"}:
        raise HTTPException(422, "Aperçu indisponible pour ce format")
    audit(db, p.org_id, p.user.id, "attachment.download", attachment.id)
    return {"url": storage.signed_url(attachment.object_key, attachment.filename, preview), "expires_in": 120}


@router.get("/categories", tags=["categories"])
def categories(p=Depends(agent), db=Depends(get_db, scope="function")):
    return [category_view(db, cat) for cat in db.scalars(select(Category).where(Category.org_id == p.org_id, Category.archived.is_(False)))]


def save_category(db, p, data, category=None):
    if data.assignee_id:
        member = db.scalar(select(Membership).where(Membership.org_id == p.org_id, Membership.user_id == data.assignee_id, Membership.active.is_(True), Membership.role != "reader"))
        if not member:
            raise HTTPException(422, "Responsable d'assignation non autorisé")
    category = category or Category(org_id=p.org_id, name=data.name, definition={}, version=0)
    category.name, category.version = data.name, category.version + 1
    category.definition = data.model_dump(exclude={"name"})
    db.add(category)
    db.flush()
    db.add(CategoryVersion(org_id=p.org_id, category_id=category.id, version=category.version, definition={"name": category.name, **category.definition}))
    job = create_reclassification(db, p.org_id, category, p.user.id)
    audit(db, p.org_id, p.user.id, "category.saved", category.id, version=category.version)
    return {"category": category_view(db, category), "job_id": job.id}


@router.post("/categories", tags=["categories"], status_code=201)
def category_create(data: CategoryInput, p=Depends(admin), db=Depends(get_db, scope="function")):
    return save_category(db, p, data)


@router.put("/categories/{category_id}", tags=["categories"])
def category_update(category_id: str, data: CategoryInput, p=Depends(admin), db=Depends(get_db, scope="function")):
    return save_category(db, p, data, scoped(db, Category, category_id, p.org_id, lock=True))


@router.post("/categories/{category_id}/test", tags=["categories"])
def category_test(category_id: str, sample: int = Query(20, ge=1, le=20), p=Depends(admin), db=Depends(get_db, scope="function"), ai=Depends(get_ai)):
    cat = scoped(db, Category, category_id, p.org_id)
    rows = list(db.scalars(select(Message).where(Message.org_id == p.org_id, Message.spam_verdict == "legitimate").order_by(Message.received_at.desc()).limit(sample)))
    results = []
    for m in rows:
        labels, _, _, _ = classify(db, p.org_id, m.text, ai, categories=[cat])
        results.append({"id": m.id, "labels": labels})
    # No correctness claim is possible without independent human labels.
    return {"total": len(rows), "matched": sum(bool(r["labels"]) for r in results), "correct": None, "results": results, "note": "Correspondances, pas une mesure de précision"}


@router.post("/categories/{category_id}/reclassify", tags=["jobs"], status_code=202)
def reclassify(category_id: str, p=Depends(admin), db=Depends(get_db, scope="function")):
    job = create_reclassification(db, p.org_id, scoped(db, Category, category_id, p.org_id), p.user.id)
    return {"id": job.id}


@router.post("/categories/preview", tags=["categories"])
def category_preview(data: CategoryInput, p=Depends(admin), db=Depends(get_db, scope="function"), ai=Depends(get_ai)):
    from ..models import uid
    category = Category(id=uid(), org_id=p.org_id, name=data.name, definition=data.model_dump(exclude={"name"}), version=1)
    rows = list(db.scalars(select(Message).where(Message.org_id == p.org_id, Message.spam_verdict == "legitimate").order_by(Message.received_at.desc()).limit(20)))
    results = []
    for message in rows:
        labels, _, _, _ = classify(db, p.org_id, message.text, ai, categories=[category], use_feedback=False)
        results.append({"id": message.id, "labels": labels})
    return {"total": len(rows), "matched": sum(bool(result["labels"]) for result in results), "correct": None, "results": results}


def job_view(db, job):
    items = list(db.scalars(select(JobItem).where(JobItem.org_id == job.org_id, JobItem.job_id == job.id)))
    tabs = {"sure": [], "check": [], "rejected": []}
    for item in items:
        m = db.get(Message, item.message_id)
        tabs[item.verdict].append({"id": item.id, "from": m.sender_name if m else "Supprimé", "excerpt": m.text[:160] if m else "", "old": ", ".join(l["name"] for l in item.before) or "Non classé", "score": item.score, "verdict": None, "why": "Score insuffisant ou catégorie non confirmée"})
    return {"id": job.id, "status": job.status, "total": job.total, "processed": job.processed, "progress": job.processed/job.total if job.total else (1 if job.status == "done" else 0),
            "counts": {key: len(value) for key, value in tabs.items()}, "tabs": tabs, "category": job.params.get("category_name", ""), "error": job.error, "conflicts": job.counters.get("conflicts", 0), "rollback_conflicts": job.counters.get("rollback_conflicts", 0)}


@router.get("/jobs", tags=["jobs"])
def jobs(p=Depends(senior), db=Depends(get_db, scope="function")):
    return [job_view(db, j) for j in db.scalars(select(Job).where(Job.org_id == p.org_id, Job.kind == "reclassify").order_by(Job.created_at.desc()).limit(30))]


@router.get("/jobs/{job_id}", tags=["jobs"])
def job_detail(job_id: str, p=Depends(senior), db=Depends(get_db, scope="function")):
    return job_view(db, scoped(db, Job, job_id, p.org_id))


@router.post("/jobs/{job_id}/review", tags=["jobs"])
def job_review(job_id: str, data: BatchReview, p=Depends(senior), db=Depends(get_db, scope="function")):
    return job_view(db, review_items(db, p, job_id, [d.model_dump() for d in data.decisions]))


@router.post("/jobs/{job_id}/apply", tags=["jobs"])
def job_apply(job_id: str, p=Depends(admin), db=Depends(get_db, scope="function")):
    return job_view(db, apply_job(db, p, job_id))


@router.post("/jobs/{job_id}/cancel", tags=["jobs"])
def job_cancel(job_id: str, p=Depends(admin), db=Depends(get_db, scope="function")):
    return job_view(db, cancel_or_rollback(db, p, job_id))


@router.get("/risk/rules", tags=["risk"])
def risk_rules(p=Depends(agent), db=Depends(get_db, scope="function")):
    return [{"id": r.id, "cond": r.condition, "to": RISK_NAMES[r.minimum], "on": r.enabled, "version": r.version, "terms": r.terms} for r in db.scalars(select(RiskRule).where(RiskRule.org_id == p.org_id))]


@router.post("/risk/rules", tags=["risk"], status_code=201)
def rule_create(data: RuleInput, p=Depends(admin), db=Depends(get_db, scope="function")):
    rule = RiskRule(org_id=p.org_id, condition=data.condition, terms=data.terms, minimum=data.minimum, enabled=data.enabled, kind=data.kind)
    db.add(rule)
    db.flush()
    audit(db, p.org_id, p.user.id, "risk.rule_created", rule.id, version=1)
    return {"id": rule.id}


@router.patch("/risk/rules/{rule_id}", tags=["risk"])
def rule_toggle(rule_id: str, data: Toggle, p=Depends(admin), db=Depends(get_db, scope="function")):
    rule = scoped(db, RiskRule, rule_id, p.org_id, lock=True)
    rule.enabled, rule.version = data.enabled, rule.version+1
    audit(db, p.org_id, p.user.id, "risk.rule_changed", rule.id, version=rule.version, enabled=rule.enabled)
    return {"ok": True}


@router.get("/risk/policies", tags=["risk"])
def policies(p=Depends(agent), db=Depends(get_db, scope="function")):
    org = db.get(Organization, p.org_id)
    minutes = org.settings.get("sla_minutes", SLA_MINUTES)
    return [{"level": name, "validation": ["Un agent", "Un agent", "Agent senior", "Senior/admin, puis administrateur distinct"][i], "auto": "Jamais — validation humaine", "delay": f"{minutes[i]} min", "alerts": "Notification" if i >= 2 else "Dépassement du SLA"} for i, name in enumerate(RISK_NAMES)]


@router.put("/risk/policies", tags=["risk"])
def policy_update(data: PolicyInput, p=Depends(admin), db=Depends(get_db, scope="function")):
    if data.autosend:
        raise HTTPException(422, "Auto-envoi interdit")
    org = db.scalar(select(Organization).where(Organization.id == p.org_id).with_for_update())
    org.settings = {**org.settings, "sla_minutes": data.sla_minutes, "autosend": False}
    audit(db, p.org_id, p.user.id, "risk.policies_changed", p.org_id)
    return {"ok": True}


@router.get("/spam", tags=["spam"])
def spam_list(p=Depends(agent), db=Depends(get_db, scope="function")):
    lists = {key: [] for key in ("suspects", "spam", "quarantine", "newsletters")}
    accounts = {a.id: a for a in db.scalars(select(Account).where(Account.org_id == p.org_id))}
    for m in db.scalars(select(Message).where(Message.org_id == p.org_id, Message.spam_verdict.not_in(["pending", "legitimate"]))):
        tab = "spam" if m.spam_verdict == "automatic" else m.spam_verdict
        lists[tab].append({"id": m.id, "from": m.sender, "channel": accounts[m.account_id].channel, "score": round(m.spam_score*100), "reason": " · ".join(m.reasons), "note": "Liens neutralisés ; téléchargements dangereux bloqués" if tab == "quarantine" else ""})
    entries = list(db.scalars(select(ListEntry).where(ListEntry.org_id == p.org_id)))
    return {"counters": {"blocked": len(lists["spam"]), "suspects": len(lists["suspects"]), "fp": "Non évalué", "quarantine": len(lists["quarantine"]), "rail": sum(map(len, lists.values()))},
            "lists": lists, "blocklist": [e.value for e in entries if e.kind == "block"], "allowlist": [e.value for e in entries if e.kind == "allow"],
            "settings": {"links": True, "neutralize": True, "quarantineExec": True}}


@router.post("/spam/lists", tags=["spam"])
def list_add(data: ListInput, p=Depends(senior), db=Depends(get_db, scope="function")):
    value = data.value.casefold().strip()
    row = db.scalar(select(ListEntry).where(ListEntry.org_id == p.org_id, ListEntry.kind == data.kind, ListEntry.value == value))
    if not row:
        row = ListEntry(org_id=p.org_id, kind=data.kind, value=value)
        db.add(row)
        db.flush()
    audit(db, p.org_id, p.user.id, "spam.list_changed", row.id, kind=data.kind)
    return {"id": row.id}


@router.delete("/spam/lists/{entry_id}", tags=["spam"])
def list_delete(entry_id: str, p=Depends(senior), db=Depends(get_db, scope="function")):
    row = scoped(db, ListEntry, entry_id, p.org_id)
    db.delete(row)
    audit(db, p.org_id, p.user.id, "spam.list_removed", entry_id)
    return {"ok": True}


@router.post("/spam/{message_id}/review", tags=["spam"])
def spam_review(message_id: str, data: SpamAction, p=Depends(senior), db=Depends(get_db, scope="function")):
    message, conv = workflow.lock_message(db, p.org_id, message_id)
    if data.action == "block":
        list_add(ListInput(kind="block", value=message.sender), p, db)
        message.spam_verdict, message.status = "spam", "spam"
    else:
        files = list(db.scalars(select(Attachment).where(Attachment.org_id == p.org_id, Attachment.message_id == message.id)))
        result = spam_check(message.text, message.sender, message.metadata_, unsafe=any(a.av_status != "clean" for a in files))
        if result.verdict in {"quarantine", "automatic", "newsletters"}:
            raise HTTPException(409, "Le contrôle de sécurité interdit cette remise en circulation")
        message.spam_verdict, message.status, message.spam_score = "legitimate", "awaiting_approval", 0.0
        workflow.recompute_risk(db, message, conv)
    db.add(Feedback(org_id=p.org_id, message_id=message.id, user_id=p.user.id, kind="spam", data={"action": data.action}))
    audit(db, p.org_id, p.user.id, "spam.reviewed", message.id, action_taken=data.action)
    return {"ok": True}


@router.get("/candidates", tags=["candidates"])
def candidates(q: str = "", skill: str = "", availability: str = "", p=Depends(senior), db=Depends(get_db, scope="function")):
    rows = list(db.scalars(select(ExtractedRecord).where(ExtractedRecord.org_id == p.org_id, ExtractedRecord.kind == "cv")))
    return [candidate_view(db, row) for row in rows if (not q or q.casefold() in str(row.data).casefold()) and (not skill or skill in row.data.get("skills", [])) and (not availability or availability == row.data.get("availability"))]


@router.patch("/candidates/{candidate_id}", tags=["candidates"])
def candidate_status(candidate_id: str, data: CandidateStatus, p=Depends(senior), db=Depends(get_db, scope="function")):
    row = scoped(db, ExtractedRecord, candidate_id, p.org_id, lock=True)
    if row.kind != "cv":
        raise HTTPException(404)
    row.status = data.status
    audit(db, p.org_id, p.user.id, "candidate.status_changed", row.id)
    return candidate_view(db, row)


@router.get("/candidates/export.xlsx", tags=["candidates"])
def candidate_export(q: str = "", skill: str = "", availability: str = "", ids: str = "", p=Depends(senior), db=Depends(get_db, scope="function")):
    rows = candidates(q, skill, availability, p, db)
    selected = set(ids.split(",")) if ids else None
    workbook, output = Workbook(), io.BytesIO()
    sheet = workbook.active
    sheet.title = "Candidats"
    sheet.append(["Nom", "École", "Compétences", "Type", "Durée", "Disponibilité", "Contact", "Statut"])
    def safe(value):
        value = str(value or "")
        return "'" + value if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value
    for row in rows:
        if selected is None or row["id"] in selected:
            sheet.append([safe(v) for v in (row["name"], row["school"], ", ".join(row["skills"]), row["type"], row["duration"], row["availability"], row["contact"], row["status"])])
    workbook.save(output)
    audit(db, p.org_id, p.user.id, "candidate.exported", p.org_id)
    return Response(output.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": 'attachment; filename="candidats_social_inbox.xlsx"'})


@router.get("/statistics", tags=["statistics"])
def stats(p=Depends(current), db=Depends(get_db, scope="function")):
    return statistics(db, p.org_id)


@router.post("/category-suggestions/run", tags=["categories"], status_code=202)
def discover_categories(p=Depends(admin), db=Depends(get_db, scope="function")):
    job = Job(org_id=p.org_id, kind="discovery")
    db.add(job); db.flush()
    audit(db, p.org_id, p.user.id, "categories.discovery_requested", job.id)
    return {"id": job.id}


@router.get("/category-suggestions", tags=["categories"])
def suggestions(p=Depends(admin), db=Depends(get_db, scope="function")):
    return [{"id": s.id, "topic": s.topic, "keywords": s.keywords, "count": len(s.message_ids)} for s in db.scalars(select(CategorySuggestion).where(CategorySuggestion.org_id == p.org_id, CategorySuggestion.dismissed.is_(False), CategorySuggestion.category_id.is_(None)))]


@router.post("/category-suggestions/{suggestion_id}/accept", tags=["categories"])
def accept_suggestion(suggestion_id: str, p=Depends(admin), db=Depends(get_db, scope="function")):
    row = scoped(db, CategorySuggestion, suggestion_id, p.org_id, lock=True)
    if row.category_id:
        raise HTTPException(409, "Suggestion déjà appliquée")
    examples = list(db.scalars(select(Message.text).where(Message.org_id == p.org_id, Message.id.in_(row.message_ids[:5]))))
    result = save_category(db, p, CategoryInput(name=row.topic[:100], desc="Messages concernant " + row.topic, kw=row.keywords, pos=examples))
    row.category_id = result["category"]["id"]
    return result


@router.post("/category-suggestions/{suggestion_id}/dismiss", tags=["categories"])
def dismiss_suggestion(suggestion_id: str, p=Depends(admin), db=Depends(get_db, scope="function")):
    row = scoped(db, CategorySuggestion, suggestion_id, p.org_id, lock=True)
    row.dismissed = True
    audit(db, p.org_id, p.user.id, "category.suggestion_dismissed", row.id)
    return {"ok": True}


def account_view(account):
    name, logo, color = CHANNELS[account.channel]
    return {"id": account.id, "channel": account.channel, "name": account.name, "external_id": account.external_id, "enabled": account.enabled,
            "logo": logo, "color": color, "status": "Configuré — à tester" if account.enabled else "Désactivé", "tone": "warn",
            "detail": "Identifiants chiffrés · " + account.external_id, "metas": [{"k": "État", "v": account.last_error or "Aucun test récent"}],
            "approved_templates": account.config.get("approved_templates", []), "identity_verified": account.identity_verified}


@router.get("/accounts", tags=["administration"])
def accounts(p=Depends(admin), db=Depends(get_db, scope="function")):
    return [account_view(a) for a in db.scalars(select(Account).where(Account.org_id == p.org_id))]


def persist_account(db, p, data, account=None):
    required = {"telegram": {"bot_token", "webhook_secret"}, "email": {"refresh_token"}, "whatsapp": {"access_token", "app_secret", "verify_token"}, "facebook": {"access_token", "app_secret", "verify_token"}}[data.channel]
    if not required <= data.credentials.keys() or not all(data.credentials[k] for k in required):
        raise HTTPException(422, "Identifiants requis : " + ", ".join(sorted(required)))
    if data.channel == "telegram" and (len(data.credentials["webhook_secret"]) < 24 or not re.fullmatch(r"[A-Za-z0-9_-]+", data.credentials["webhook_secret"])):
        raise HTTPException(422, "Secret Telegram : au moins 24 caractères A-Z, 0-9, _ ou -")
    if "approved_templates" in data.config:
        raise HTTPException(422, "Les modèles approuvés doivent être synchronisés depuis Meta")
    if account and (account.channel != data.channel or account.external_id != data.external_id):
        raise HTTPException(422, "Canal et identité d'un compte existant sont immuables")
    row = account or Account(org_id=p.org_id, channel=data.channel, external_id=data.external_id)
    row.name, row.enabled, row.credentials = data.name, data.enabled, encrypt(data.credentials)
    row.identity_verified = False
    row.config = {**data.config, "approved_templates": account.config.get("approved_templates", []) if account else []}
    db.add(row)
    db.flush()
    audit(db, p.org_id, p.user.id, "account.configured", row.id)
    return account_view(row)


@router.post("/accounts", tags=["administration"], status_code=201)
def account_create(data: AccountInput, p=Depends(admin), db=Depends(get_db, scope="function")):
    return persist_account(db, p, data)


@router.put("/accounts/{account_id}", tags=["administration"])
def account_update(account_id: str, data: AccountInput, p=Depends(admin), db=Depends(get_db, scope="function")):
    return persist_account(db, p, data, scoped(db, Account, account_id, p.org_id, lock=True))


@router.patch("/accounts/{account_id}", tags=["administration"])
def account_toggle(account_id: str, data: Toggle, p=Depends(admin), db=Depends(get_db, scope="function")):
    row = scoped(db, Account, account_id, p.org_id, lock=True)
    row.enabled = data.enabled
    audit(db, p.org_id, p.user.id, "account.toggled", row.id, enabled=data.enabled)
    return account_view(row)


@router.post("/accounts/{account_id}/test", tags=["administration"])
def account_test(account_id: str, p=Depends(admin), db=Depends(get_db, scope="function"), factory=Depends(lambda: get_provider)):
    row = scoped(db, Account, account_id, p.org_id)
    started = time.monotonic()
    result = factory(row).probe()
    row.last_error = None if result.get("ok") else "webhook_not_configured"
    if row.channel in {"facebook", "whatsapp"}:
        row.identity_verified = result.get("identity_verified") is True
    audit(db, p.org_id, p.user.id, "account.tested", row.id, ok=result.get("ok", False))
    return {**result, "latencyMs": round((time.monotonic()-started)*1000)}


@router.post("/accounts/{account_id}/connect", tags=["administration"])
def account_connect(account_id: str, p=Depends(admin), db=Depends(get_db, scope="function")):
    from ..config import settings
    row = scoped(db, Account, account_id, p.org_id, lock=True)
    provider = get_provider(row)
    if row.channel in {"facebook", "whatsapp"}:
        probe = provider.probe()
        if probe.get("identity_verified") is not True:
            raise ProviderFailure("connected_identity_not_verified")
        row.identity_verified = True
        db.flush()  # Enforce the global binding before changing a provider's callback.
    result = provider.configure_webhook(settings().public_url + "/api/v1/webhooks/" + row.id)
    if row.channel == "email":
        row.config = {**row.config, "watch_expiration": result.get("expiration"), "watch_enabled": True}
        db.add(Job(org_id=p.org_id, kind="gmail_sync", params={"account_id": row.id}))
    audit(db, p.org_id, p.user.id, "account.connected", row.id)
    return {"ok": True, "dashboardSetupRequired": result.get("dashboard_setup_required", False)}


@router.post("/accounts/{account_id}/sync", tags=["administration"], status_code=202)
def account_sync(account_id: str, p=Depends(admin), db=Depends(get_db, scope="function")):
    row = scoped(db, Account, account_id, p.org_id)
    if row.channel != "email":
        raise HTTPException(422, "Synchronisation réservée à Gmail")
    job = Job(org_id=p.org_id, kind="gmail_sync", params={"account_id": row.id})
    db.add(job)
    db.flush()
    return {"id": job.id}


@router.post("/accounts/{account_id}/templates/sync", tags=["administration"])
def templates_sync(account_id: str, p=Depends(admin), db=Depends(get_db, scope="function")):
    row = scoped(db, Account, account_id, p.org_id, lock=True)
    templates = get_provider(row).approved_templates()
    row.config = {**row.config, "approved_templates": templates}
    audit(db, p.org_id, p.user.id, "account.templates_synced", row.id, count=len(templates))
    return {"templates": templates}


@router.get("/spam/lists", tags=["spam"])
def sender_lists(p=Depends(agent), db=Depends(get_db, scope="function")):
    return [{"id": row.id, "kind": row.kind, "value": row.value} for row in db.scalars(select(ListEntry).where(ListEntry.org_id == p.org_id))]


@router.get("/team", tags=["administration"])
def team(p=Depends(admin), db=Depends(get_db, scope="function")):
    rows = db.execute(select(User, Membership).join(Membership, Membership.user_id == User.id).where(Membership.org_id == p.org_id)).all()
    return [{"id": m.id, "user_id": u.id, "name": u.name, "email": u.email, "role": m.role, "active": m.active,
             "can": {"reader": "Statistiques", "agent": "Jusqu'à Moyen", "senior": "Élevé et 1re validation Critique", "admin": "Tous niveaux"}[m.role]} for u, m in rows]


@router.post("/team", tags=["administration"], status_code=201)
def team_create(data: UserInput, p=Depends(admin), db=Depends(get_db, scope="function")):
    email = data.email.strip().casefold()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise HTTPException(422, "Adresse invalide")
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "Compte existant : rattachement inter-organisation interdit")
    user = User(email=email, name=data.name, password_hash=passwords.hash(data.password), phone=data.phone)
    db.add(user)
    db.flush()
    member = Membership(org_id=p.org_id, user_id=user.id, role=data.role)
    db.add(member)
    db.flush()
    audit(db, p.org_id, p.user.id, "team.created", member.id, role=data.role)
    return {"id": member.id}


@router.patch("/team/{membership_id}", tags=["administration"])
def team_update(membership_id: str, data: RoleInput, p=Depends(admin), db=Depends(get_db, scope="function")):
    # Lock all organization memberships in a consistent order before protecting the last admin.
    members = list(db.scalars(select(Membership).where(Membership.org_id == p.org_id).order_by(Membership.id).with_for_update().execution_options(populate_existing=True)))
    member = next((m for m in members if m.id == membership_id), None)
    if not member:
        raise HTTPException(404)
    if member.role == "admin" and member.active and (data.role != "admin" or not data.active) and sum(m.role == "admin" and m.active for m in members) <= 1:
        raise HTTPException(409, "Le dernier administrateur doit rester actif")
    member.role, member.active = data.role, data.active
    db.execute(delete(AuthSession).where(AuthSession.org_id == p.org_id, AuthSession.user_id == member.user_id))
    audit(db, p.org_id, p.user.id, "team.updated", member.id, role=data.role, active=data.active)
    return {"ok": True}


@router.post("/knowledge", tags=["knowledge"], status_code=201)
def knowledge_create(data: KnowledgeInput, p=Depends(admin), db=Depends(get_db, scope="function")):
    row = KnowledgeDocument(org_id=p.org_id, **data.model_dump())
    db.add(row)
    db.flush()
    # Stable overlapping chunks; source version/model stored alongside vectors on first use.
    for ordinal, start in enumerate(range(0, len(data.text), 1000)):
        db.add(KnowledgeChunk(org_id=p.org_id, document_id=row.id, text=data.text[start:start+1200], ordinal=ordinal, version=1))
    audit(db, p.org_id, p.user.id, "knowledge.created", row.id, approved=row.approved)
    return {"id": row.id}


@router.get("/knowledge", tags=["knowledge"])
def knowledge_list(p=Depends(admin), db=Depends(get_db, scope="function")):
    return [{"id": d.id, "title": d.title, "version": d.version, "approved": d.approved, "roles": d.roles} for d in db.scalars(select(KnowledgeDocument).where(KnowledgeDocument.org_id == p.org_id))]


@router.delete("/knowledge/{document_id}", tags=["knowledge"])
def knowledge_revoke(document_id: str, p=Depends(admin), db=Depends(get_db, scope="function")):
    doc = scoped(db, KnowledgeDocument, document_id, p.org_id, lock=True)
    doc.approved = False
    db.execute(delete(KnowledgeChunk).where(KnowledgeChunk.org_id == p.org_id, KnowledgeChunk.document_id == doc.id))
    audit(db, p.org_id, p.user.id, "knowledge.revoked", doc.id)
    return {"ok": True}


@router.get("/audit", tags=["administration"])
def audit_list(offset: int = Query(0, ge=0), p=Depends(admin), db=Depends(get_db, scope="function")):
    return [{"id": a.id, "action": a.action, "actor_id": a.actor_id, "resource_id": a.resource_id, "details": a.details, "created_at": a.created_at.isoformat()} for a in db.scalars(select(AuditLog).where(AuditLog.org_id == p.org_id).order_by(AuditLog.created_at.desc()).offset(offset).limit(100))]


@router.get("/notifications", tags=["administration"])
def notification_status(p=Depends(admin), db=Depends(get_db, scope="function")):
    return [{"id": row.id, "resource_id": row.resource_id, "channel": row.channel, "status": row.status, "error": row.error} for row in db.scalars(select(Notification).where(Notification.org_id == p.org_id).order_by(Notification.created_at.desc()).limit(100))]


@router.post("/outbox/{outbox_id}/reconcile", tags=["delivery"])
def reconcile(outbox_id: str, data: ReconcileInput, p=Depends(admin), db=Depends(get_db, scope="function")):
    initial = scoped(db, Outbox, outbox_id, p.org_id)
    message, _ = workflow.lock_message(db, p.org_id, initial.message_id)
    row = scoped(db, Outbox, outbox_id, p.org_id, lock=True)
    if row.status != "unknown":
        raise HTTPException(409, "Seule une livraison inconnue peut être rapprochée")
    # Explicit human attestation of observed delivery. Never authorizes resending.
    row.provider_id, row.status = data.provider_id, "sent"
    message.status, message.sent_at = "sent", now()
    scoped(db, Draft, row.draft_id, p.org_id).status = "sent"
    db.add(Feedback(org_id=p.org_id, message_id=message.id, user_id=p.user.id, kind="delivery_reconciliation", data={"evidence": data.evidence}))
    audit(db, p.org_id, p.user.id, "delivery.reconciled", row.id)
    return {"ok": True}


@router.delete("/privacy/messages/{message_id}", tags=["privacy"])
def erase_message(message_id: str, p=Depends(admin), db=Depends(get_db, scope="function"), storage=Depends(get_storage)):
    from ..services.retention import erase
    message, _ = workflow.lock_message(db, p.org_id, message_id)
    erase(db, message, storage, p.user.id)
    return {"ok": True}


@router.get("/bootstrap", tags=["dashboard"])
def bootstrap(p=Depends(current), db=Depends(get_db, scope="function")):
    cursor = db.scalar(select(func.max(Event.id)).where(Event.org_id == p.org_id)) or 0
    org = db.get(Organization, p.org_id)
    data = {"eventCursor": cursor, "user": {"id": p.user.id, "name": p.user.name, "email": p.user.email, "role": p.role, "organization": org.name},
            "stats": statistics(db, p.org_id), "riskPolicies": policies(p, db) if p.role != "reader" else [], "messages": [], "categories": [], "candidates": [], "channels": [], "team": [], "hardRules": []}
    if p.role != "reader":
        data["messages"] = []  # Inbox pages are fetched separately with the current server-side filters.
        data["pendingTotal"] = db.scalar(select(func.count()).select_from(Message).where(Message.org_id == p.org_id, Message.spam_verdict.in_(["pending", "legitimate"]), Message.status.not_in(["sent", "delivered", "rejected", "spam", "quarantine", "erased"])))
        data["categories"], data["spam"], data["hardRules"] = categories(p, db), spam_list(p, db), risk_rules(p, db)
    if p.role in {"senior", "admin"}:
        data["candidates"], data["jobs"] = candidates("", "", "", p, db), jobs(p, db)
    if p.role == "admin":
        data["channels"], data["team"] = accounts(p, db), team(p, db)
    data["riskStats"] = {"distribution": data["stats"]["riskDist"], "quality": [{"k": "Risques manqués", "v": "Non évalué"}, {"k": "Règles actives", "v": str(sum(r["on"] for r in data["hardRules"]))}]}
    return data
