"""DB jobs/outbox are authoritative; periodic dispatch repairs Redis publish failures."""
from datetime import timedelta
from celery import Celery
from sqlalchemy import select
from .config import settings
from . import db as database
from .models import Account, Job, Outbox, Notification, now, utc
from .providers.ai import get_ai
from .providers.channels import get_provider
from .providers.files import get_scanner, get_storage, get_extractor
from .services.processing import process_message, ingest
from .services.jobs import run_reclassification
from .services.delivery import deliver, recover_uncertain
from .services.workflow import sweep_sla

# Routing remains compatible with messages already present in the old queues.
# Each worker uses the existing job/outbox locking and validation implementation.
JOB_QUEUES = {
    "process": "attachments",
    "reclassify": "classification",
    "discovery": "classification",
    "extract_cv": "documents",
    "gmail_sync": "connectors",
    "gmail_watch": "connectors",
}

def queue_for_job(kind: str) -> str:
    # Unknown kinds reach the existing failure path instead of becoming stranded.
    return JOB_QUEUES.get(kind, "classification")

celery = Celery("social_inbox", broker=settings().redis_url, backend=settings().redis_url)
celery.conf.update(task_acks_late=True, task_reject_on_worker_lost=True, worker_prefetch_multiplier=1,
                   broker_connection_retry_on_startup=True, task_ignore_result=True,
                   broker_transport_options={"visibility_timeout": 3600},
                   beat_schedule={"dispatch": {"task": "app.worker.dispatch", "schedule": 5.0},
                                  "sla": {"task": "app.worker.maintenance", "schedule": 60.0}})


@celery.task
def dispatch():
    with database.transaction() as db:
        stale = db.scalars(select(Job).where(Job.status == "running", Job.updated_at < now()-timedelta(minutes=10)).with_for_update(skip_locked=True))
        for job in stale:
            job.status = "queued" if job.attempts < 5 else "failed"
        jobs = list(db.execute(select(Job.id, Job.kind).where(Job.status == "queued", Job.updated_at <= now()).limit(100)))
        outbox = list(db.scalars(select(Outbox.id).where(Outbox.status == "queued", Outbox.next_attempt <= now()).limit(100)))
        alerts = list(db.scalars(select(Notification.id).where(Notification.status == "queued", Notification.next_attempt <= now()).limit(100)))
    for identity, kind in jobs:
        run_job.apply_async(args=[identity], queue=queue_for_job(kind))
    for identity in outbox:
        send_message.apply_async(args=[identity], queue="sending")
    for identity in alerts:
        notify.apply_async(args=[identity], queue="notifications")


@celery.task
def run_job(job_id):
    with database.transaction() as db:
        job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
        if not job or job.status != "queued" or job.cancel_requested:
            return
        job.status, job.updated_at, job.attempts, job.error = "running", now(), job.attempts + 1, None
        kind, org_id, params = job.kind, job.org_id, job.params
    try:
        if kind == "reclassify":
            run_reclassification(job_id, database.SessionLocal, get_ai())
            return
        with database.transaction() as db:
            job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
            if kind == "process":
                retry_needed = process_message(db, org_id, params["message_id"], get_ai(), get_provider, get_scanner(), get_storage(), get_extractor())
                if retry_needed:
                    job.status = "queued" if job.attempts < 5 else "failed"
                    job.updated_at = now()+timedelta(seconds=30*2**job.attempts)
                    job.error = "attachment_processing_failed"
                    return
            elif kind == "gmail_sync":
                account = db.scalar(select(Account).where(Account.id == params["account_id"], Account.org_id == org_id).with_for_update())
                if account.enabled:
                    messages, cursor = get_provider(account).sync_gmail()
                    for incoming in messages:
                        ingest(db, account, incoming)
                    account.sync_cursor = cursor
            elif kind == "gmail_watch":
                account = db.scalar(select(Account).where(Account.id == params["account_id"], Account.org_id == org_id).with_for_update())
                if account.enabled:
                    result = get_provider(account).configure_webhook(settings().public_url + "/api/v1/webhooks/" + account.id)
                    account.config = {**account.config, "watch_expiration": result["expiration"], "watch_enabled": True}
            elif kind == "discovery":
                from .services.discovery import discover
                from .security import audit
                suggestions = discover(db, org_id, get_ai())
                audit(db, org_id, None, "categories.discovered", job.id, count=len(suggestions))
            elif kind == "extract_cv":
                from .services.jobs import extract_historical
                if not extract_historical(db, job, get_ai()):
                    job.status, job.updated_at = "cancelled", now()
                    return
            else:
                raise ValueError("unknown_job_kind")
            job.status, job.updated_at = "done", now()
    except Exception as exc:
        with database.transaction() as db:
            job = db.get(Job, job_id)
            if job.cancel_requested:
                job.status = "cancelled"
            else:
                job.status = "queued" if job.attempts < 5 else "failed"
                job.updated_at = now() + timedelta(seconds=min(3600, 30 * 2 ** job.attempts))
                job.error = type(exc).__name__  # Never persist provider tokens/PII in exception strings.
            from .security import audit
            audit(db, job.org_id, None, "job." + job.status, job.id, attempt=job.attempts)


@celery.task
def send_message(outbox_id):
    deliver(outbox_id, database.SessionLocal, get_provider)


@celery.task
def notify(identity):
    from .providers.alerts import AlertProvider
    from .services.notifications import send_alert
    send_alert(identity, database.SessionLocal, AlertProvider())


@celery.task
def maintenance():
    from .services.retention import purge_expired
    with database.transaction() as db:
        recover_uncertain(db)
        sweep_sla(db)
        purge_expired(db, get_storage())
        from .services.notifications import recover_alerts
        recover_alerts(db)
    with database.transaction() as db:
        import time
        accounts = db.scalars(select(Account).where(Account.channel == "email", Account.enabled.is_(True)).with_for_update(skip_locked=True))
        for account in accounts:
            if account.config.get("watch_enabled") and int(account.config.get("watch_expiration") or 0) < (time.time()+86400)*1000:
                jobs = list(db.scalars(select(Job).where(Job.org_id == account.org_id, Job.kind == "gmail_watch", Job.status.in_(["queued", "running"]))))
                if not any(job.params.get("account_id") == account.id for job in jobs):
                    db.add(Job(org_id=account.org_id, kind="gmail_watch", params={"account_id": account.id}))
