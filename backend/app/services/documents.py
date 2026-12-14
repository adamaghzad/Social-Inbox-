import hashlib
import re
import json
import copy
from datetime import timedelta
from sqlalchemy import select
from ..models import ExtractedRecord, now
from ..providers.ai import CVOutput
from .engine import normalized


def record_digest(row):
    return hashlib.sha256(json.dumps({"data": row.data, "provenance": row.provenance, "status": row.status}, sort_keys=True).encode()).hexdigest()


def extract_candidate(db, message, attachment, ai, journal=None):
    text = attachment.extracted_text or ""
    if not text.strip():
        return None
    result = ai.structured("Extract administrative CV fields only. Preserve literal values from the document. Absent fields must be null or empty lists. Never rank or reject applicants.", {"document": text[:24000]}, CVOutput)
    data = result.model_dump()
    # A generated field must appear in the actual source. Unsupported values remain absent.
    provenance = {}
    for field, value in list(data.items()):
        values = value if isinstance(value, list) else [value] if value else []
        retained = []
        for item in values:
            page = next((p for p in attachment.provenance if normalized(item) in normalized(p["text"])), None)
            if page:
                retained.append(item)
                provenance.setdefault(field, []).append({"attachment_id": attachment.id, "page": page.get("page"), "quote": item})
        data[field] = retained if isinstance(value, list) else retained[0] if retained else None
    if not data.get("email"):
        match = re.search(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", text)
        if match:
            data["email"] = match.group(0)
            page = next((p for p in attachment.provenance if match.group(0) in p["text"]), {})
            provenance["email"] = [{"attachment_id": attachment.id, "page": page.get("page"), "quote": match.group(0)}]
    key = "email:" + data["email"].casefold() if data.get("email") else "sha256:" + attachment.sha256
    # Same bytes or same email only. Names never establish identity.
    existing = list(db.scalars(select(ExtractedRecord).where(ExtractedRecord.org_id == message.org_id, ExtractedRecord.kind == "cv")))
    row = next((r for r in existing if r.dedup_key == key or attachment.sha256 in r.provenance.get("hashes", [])), None)
    before = copy.deepcopy({"data": row.data, "provenance": row.provenance, "status": row.status}) if row else None
    file = {"id": attachment.id, "n": attachment.filename, "m": "Antivirus : clean"}
    if row:
        merged = {**row.data, **{k: v for k, v in data.items() if v}}
        merged["files"] = list({f["id"]: f for f in row.data.get("files", []) + [file]}.values())
        row.data = merged
        row.provenance = {**row.provenance, **provenance, "hashes": sorted(set(row.provenance.get("hashes", []) + [attachment.sha256]))}
    else:
        data["files"] = [file]
        row = ExtractedRecord(org_id=message.org_id, kind="cv", message_id=message.id, attachment_id=attachment.id,
                              dedup_key=key, data=data, provenance={**provenance, "hashes": [attachment.sha256]}, expires_at=now()+timedelta(days=365))
        db.add(row)
    db.flush()
    if journal is not None:
        journal.append({"record_id": row.id, "before": before, "after_hash": record_digest(row)})
    return row


def extract_invoice(db, message, attachment):
    text = attachment.extracted_text or ""
    patterns = {"number": r"(?:facture|invoice)\s*(?:n[°o.]?|#)?\s*[:\-]?\s*([A-Z0-9][A-Z0-9/\-]{2,})",
                "order_reference": r"\b(CMD-[A-Z0-9-]+)\b", "amount": r"(?:total|montant)\s*[:\-]?\s*(\d[\d\s.,]*)\s*(?:MAD|DH|EUR|USD)",
                "currency": r"\b(MAD|DH|EUR|USD)\b", "date": r"\b(\d{2}[/.-]\d{2}[/.-]\d{4})\b"}
    data, provenance = {}, {}
    for field, pattern in patterns.items():
        match = re.search(pattern, text, re.I)
        data[field] = match.group(1).strip() if match else None
        if match:
            page = next((p for p in attachment.provenance if match.group(0) in p["text"]), {})
            provenance[field] = {"attachment_id": attachment.id, "page": page.get("page"), "quote": match.group(1)}
    key = "sha256:" + attachment.sha256
    row = db.scalar(select(ExtractedRecord).where(ExtractedRecord.org_id == message.org_id, ExtractedRecord.kind == "invoice", ExtractedRecord.dedup_key == key))
    if not row:
        row = ExtractedRecord(org_id=message.org_id, kind="invoice", message_id=message.id, attachment_id=attachment.id,
                              dedup_key=key, data=data, provenance=provenance, expires_at=now()+timedelta(days=365))
        db.add(row)
    return row
