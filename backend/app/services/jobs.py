from fastapi import HTTPException
from sqlalchemy import select
from ..models import Category, CategoryVersion, Example, Message, Job, JobItem, Feedback, Attachment, ExtractedRecord, now
from ..security import audit, scoped
from .intelligence import classify
from .workflow import lock_message, recompute_risk


def create_reclassification(db, org_id, category, actor_id):
    examples = list(db.scalars(select(Example).where(Example.org_id == org_id, Example.category_id == category.id)))
    definition = {**category.definition, "pos": category.definition.get("pos", []) + [e.text for e in examples if e.positive],
                  "neg": category.definition.get("neg", []) + [e.text for e in examples if not e.positive]}
    ids = list(db.scalars(select(Message.id).where(Message.org_id == org_id, Message.spam_verdict == "legitimate")))
    job = Job(org_id=org_id, kind="reclassify", total=len(ids), params={"category_id": category.id, "category_name": category.name,
              "category_version": category.version, "definition": definition, "message_ids": ids})
    db.add(job)
    db.flush()
    audit(db, org_id, actor_id, "job.created", job.id, version=category.version)
    return job


def run_reclassification(job_id, session_factory, ai):
    # Each message is its own transaction: progress survives restart and cancellation is visible.
    with session_factory.begin() as db:
        job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
        if not job or job.cancel_requested or job.status in {"cancelled", "rolled_back", "applied", "done"}:
            return
        params, org_id = job.params, job.org_id
        job.status, job.updated_at = "running", now()
    for message_id in params["message_ids"]:
        with session_factory.begin() as db:
            job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
            if job.cancel_requested:
                job.status = "cancelled"
                audit(db, org_id, None, "job.cancelled", job.id)
                return
            existing = db.scalar(select(JobItem).where(JobItem.org_id == org_id, JobItem.job_id == job_id, JobItem.message_id == message_id))
            if existing:
                continue
            message = db.scalar(select(Message).where(Message.id == message_id, Message.org_id == org_id))
            if not message:
                job.processed += 1
                continue
            cat = Category(id=params["category_id"], org_id=org_id, name=params["category_name"], definition=params["definition"], version=params["category_version"])
            labels, _, _, _ = classify(db, org_id, message.text, ai, categories=[cat], use_feedback=False, include_rejected=True)
            label = next(iter(labels), None)
            verdict, score = (label["verdict"], label["score"]) if label else ("rejected", 0.0)
            db.add(JobItem(org_id=org_id, job_id=job_id, message_id=message.id, score=score, verdict=verdict,
                           before=message.labels, revision=message.category_revision))
            job.processed += 1
            job.updated_at = now()
            counters = dict(job.counters)
            counters[verdict] = counters.get(verdict, 0) + 1
            job.counters = counters
            audit(db, org_id, None, "job.progress", job.id, processed=job.processed, total=job.total)
    with session_factory.begin() as db:
        job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
        job.status = "cancelled" if job.cancel_requested else "done"
        job.updated_at = now()
        audit(db, org_id, None, "job." + job.status, job.id)


def review_items(db, principal, job_id, decisions):
    job = scoped(db, Job, job_id, principal.org_id, lock=True)
    if job.status != "done":
        raise HTTPException(409, "Analyse non terminée")
    for decision in decisions:
        item = scoped(db, JobItem, decision["id"], principal.org_id, lock=True)
        if item.job_id != job.id:
            raise HTTPException(404, "Résultat introuvable")
        message = scoped(db, Message, item.message_id, principal.org_id)
        previous = item.verdict
        item.verdict = "sure" if decision["accept"] else "rejected"
        counters = dict(job.counters)
        counters[previous] = max(0, counters.get(previous, 0)-1)
        counters[item.verdict] = counters.get(item.verdict, 0)+1
        job.counters = counters
        db.add(Example(org_id=principal.org_id, category_id=job.params["category_id"], text=message.text[:12000], positive=decision["accept"], message_id=message.id))
        db.add(Feedback(org_id=principal.org_id, message_id=message.id, user_id=principal.user.id, kind="category", data={"job_id": job.id, "accept": decision["accept"]}))
    audit(db, principal.org_id, principal.user.id, "job.reviewed", job.id, count=len(decisions))
    return job


def apply_job(db, principal, job_id):
    job = scoped(db, Job, job_id, principal.org_id, lock=True)
    if job.status != "done" or job.cancel_requested:
        raise HTTPException(409, "Job non applicable")
    conflicts = 0
    for item in db.scalars(select(JobItem).where(JobItem.org_id == principal.org_id, JobItem.job_id == job.id, JobItem.verdict == "sure").order_by(JobItem.message_id)):
        message, conv = lock_message(db, principal.org_id, item.message_id)
        if message.category_revision != item.revision or message.spam_verdict != "legitimate":
            conflicts += 1
            continue
        label = {"id": job.params["category_id"], "name": job.params["category_name"], "version": job.params["category_version"],
                 "score": item.score, "verdict": "sure", "risk": job.params["definition"].get("risk", 0), "source": "reclassification"}
        message.labels = [x for x in message.labels if x["id"] != label["id"]] + [label]
        message.category_revision += 1
        item.applied_revision = message.category_revision
        recompute_risk(db, message, conv)
        if job.params["definition"].get("actions", {}).get("extract"):
            db.add(Job(org_id=principal.org_id, kind="extract_cv", params={"parent_job_id": job.id, "item_id": item.id, "message_id": message.id}))
        # Historical classification never creates drafts, approvals or outbound events.
    job.status = "applied"
    job.counters = {**job.counters, "conflicts": conflicts}
    audit(db, principal.org_id, principal.user.id, "job.applied", job.id, conflicts=conflicts)
    return job


def cancel_or_rollback(db, principal, job_id):
    job = scoped(db, Job, job_id, principal.org_id, lock=True)
    if job.status in {"rolled_back", "cancelled"}:
        return job
    job.cancel_requested = True
    conflicts = 0
    if job.status == "applied":
        items = db.scalars(select(JobItem).where(JobItem.org_id == principal.org_id, JobItem.job_id == job.id, JobItem.applied_revision.is_not(None)).order_by(JobItem.message_id))
        for item in items:
            message, conv = lock_message(db, principal.org_id, item.message_id)
            if message.category_revision != item.applied_revision:
                conflicts += 1
                continue
            message.labels = item.before
            message.category_revision += 1
            item.rolled_back = True
            # Risk is deliberately not lowered by rollback.
            from .documents import record_digest
            for change in reversed(item.extraction_snapshot.get("changes", [])):
                record = db.scalar(select(ExtractedRecord).where(ExtractedRecord.org_id == principal.org_id, ExtractedRecord.id == change["record_id"]).with_for_update())
                if not record:
                    continue
                if record_digest(record) != change["after_hash"]:
                    conflicts += 1
                    continue
                if change["before"] is None:
                    db.delete(record)
                else:
                    record.data, record.provenance, record.status = change["before"]["data"], change["before"]["provenance"], change["before"]["status"]
        job.status = "rolled_back"
    else:
        job.status = "cancelled"
    job.counters = {**job.counters, "rollback_conflicts": conflicts}
    audit(db, principal.org_id, principal.user.id, "job." + job.status, job.id, conflicts=conflicts)
    return job


def extract_historical(db, job, ai):
    from .documents import extract_candidate
    parent = scoped(db, Job, job.params["parent_job_id"], job.org_id, lock=True)
    if parent.status != "applied" or parent.cancel_requested:
        return False
    item = scoped(db, JobItem, job.params["item_id"], job.org_id, lock=True)
    if item.extraction_snapshot.get("complete"):
        return True
    message, _ = lock_message(db, job.org_id, job.params["message_id"])
    if message.spam_verdict != "legitimate" or message.status == "erased":
        return False
    journal = []
    for attachment in db.scalars(select(Attachment).where(Attachment.org_id == job.org_id, Attachment.message_id == message.id, Attachment.av_status == "clean")):
        if attachment.extracted_text:
            extract_candidate(db, message, attachment, ai, journal)
    item.extraction_snapshot = {"complete": True, "changes": journal}
    audit(db, job.org_id, None, "job.cv_extracted", parent.id, count=len(journal))
    return True
