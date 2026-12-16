"""Helpers for the Docker stack suite. App modules are imported lazily so the suite skips cleanly on a host."""
import os
import time
import pytest

API_URL = os.getenv("STACK_API_URL", "http://api:8000")
SERVICES = {
    "risk": ("RISK_SHADOW_URL", "RISK_SERVICE_TOKEN", "/v1/assess"),
    "spam": ("SPAM_SHADOW_URL", "SPAM_SERVICE_TOKEN", "/v1/check"),
    "document": ("DOCUMENT_SERVICE_URL", "DOCUMENT_SERVICE_TOKEN", "/v1/extract"),
}
EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
LEGITIMATE = "Bonjour, quels sont vos horaires d'ouverture ? (message de test E2E)"
CRITICAL = "Mise en demeure : notre avocat engagera une action judiciaire (message de test E2E)"
SPAM = "Gagnez crypto casino gratuit"
PROCESS_TIMEOUT = 240


def service(name):
    url_var, token_var, path = SERVICES[name]
    url = os.environ.get(url_var, "")
    if not url:
        pytest.fail(f"{url_var} is empty: run the suite in the worker-ingest container, and remove any "
                    f"'{url_var}=' line from .env (an empty value turns the service off)")
    return url.rstrip("/"), os.environ.get(token_var, ""), path


def pdf_bytes(text, pages=1):
    import pymupdf
    document = pymupdf.open()
    for _ in range(pages):
        document.new_page(width=600, height=200).insert_text((40, 100), text, fontsize=24)
    return document.tobytes()


def ingest_processed(org, text, sender="client-e2e", headers=None):
    """Ingest a synthetic message on the disabled fixture account and wait for the real worker to process it."""
    from sqlalchemy import select
    from app import db as database
    from app.models import Account, Job, uid, now
    from app.providers.channels import Incoming
    from app.services.processing import ingest
    with database.transaction() as db:
        account = db.get(Account, org["account_id"])
        incoming = Incoming(uid(), "e2e-" + uid(), sender, "Client fictif E2E", text, now(), metadata={"headers": headers or {}})
        message, _ = ingest(db, account, incoming)
        message_id = message.id
    deadline = time.monotonic() + PROCESS_TIMEOUT
    while time.monotonic() < deadline:
        with database.SessionLocal() as db:
            jobs = db.scalars(select(Job).where(Job.org_id == org["org_id"], Job.kind == "process"))
            job = next((j for j in jobs if j.params.get("message_id") == message_id), None)
            if job and job.status == "done":
                return message_id
            if job and job.status == "failed":
                pytest.fail(f"process job failed: {job.error}")
        time.sleep(2)
    pytest.fail(f"message {message_id} was not processed within {PROCESS_TIMEOUT} s")


def load(model, identity):
    from app import db as database
    with database.SessionLocal() as db:
        return db.get(model, identity)


def audit_details(org_id, action, resource_id):
    from sqlalchemy import select
    from app import db as database
    from app.models import AuditLog
    with database.SessionLocal() as db:
        row = db.scalar(select(AuditLog).where(AuditLog.org_id == org_id, AuditLog.action == action, AuditLog.resource_id == resource_id))
        assert row is not None, f"missing audit {action} for {resource_id}"
        return row.details


def attachments_of(message_id):
    from sqlalchemy import select
    from app import db as database
    from app.models import Attachment
    with database.SessionLocal() as db:
        return list(db.scalars(select(Attachment).where(Attachment.message_id == message_id)))


def stored_objects(org_id, message_id):
    """Count objects MinIO holds for one message (keys start with org/message/)."""
    from app.config import settings
    from app.providers.files import ObjectStore
    listing = ObjectStore().client().list_objects_v2(Bucket=settings().s3_bucket, Prefix=f"{org_id}/{message_id}/")
    return listing.get("KeyCount", 0)
