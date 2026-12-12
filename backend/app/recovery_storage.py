"""Local restore drill: copy referenced objects to a private temporary bucket and verify bytes."""
import hashlib
import json
import uuid
from urllib.parse import quote
import httpx
from sqlalchemy import select, func
from .config import settings
from .db import SessionLocal
from .models import Attachment, Account
from .providers.files import ObjectStore


def check_local_environment():
    if settings().environment not in {"development", "test"}:
        raise RuntimeError("Restore drill is restricted to local development/test")
    with SessionLocal() as db:
        if db.scalar(select(func.count()).select_from(Account).where(Account.enabled.is_(True))):
            raise RuntimeError("Disable live provider accounts before running a local demonstration drill")


def main():
    check_local_environment()
    with SessionLocal() as db:
        references = list(db.execute(select(Attachment.object_key, Attachment.sha256).where(
            Attachment.object_key.is_not(None), Attachment.av_status == "clean")))
    store, identity = ObjectStore(), uuid.uuid4().hex
    client, source = store.client(), settings().s3_bucket
    bucket, marker = "inbox-restore-"+identity, "recovery-drill/"+identity
    created, copied = False, []
    checks = {"referenced_files": len(references), "verified_objects": 0}
    try:
        client.create_bucket(Bucket=bucket)
        created = True
        client.put_bucket_encryption(Bucket=bucket, ServerSideEncryptionConfiguration={
            "Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]})
        content = b"Explicit synthetic storage-restoration fixture"
        store.put(marker, content, "text/plain")
        references.append((marker, hashlib.sha256(content).hexdigest()))
        for key, expected in references:
            original = client.get_object(Bucket=source, Key=key)
            with original["Body"] as body:
                data = body.read(settings().max_attachment_bytes+1)
            if len(data) > settings().max_attachment_bytes or (expected and hashlib.sha256(data).hexdigest() != expected):
                raise RuntimeError("Source object is oversized or its integrity does not match the database")
            copied.append(key)
            client.put_object(Bucket=bucket, Key=key, Body=data, ContentType=original.get("ContentType", "application/octet-stream"), ServerSideEncryption="AES256")
            restored = client.get_object(Bucket=bucket, Key=key)
            with restored["Body"] as body:
                verified = body.read(settings().max_attachment_bytes+1)
            if hashlib.sha256(verified).digest() != hashlib.sha256(data).digest() or restored.get("ServerSideEncryption") != "AES256":
                raise RuntimeError("Restored encrypted object failed integrity verification")
            checks["verified_objects"] += 1
        anonymous = httpx.get(settings().s3_endpoint.rstrip("/")+"/"+bucket+"/"+quote(marker, safe="/"), timeout=5)
        if anonymous.status_code != 403:
            raise RuntimeError("Temporary restore bucket allowed anonymous access")
        checks["private_encrypted_object_restore"] = True
    finally:
        # Only this invocation's unique marker/bucket are removed; never touch a live object.
        store.delete(marker)
        if created:
            for key in set(copied):
                client.delete_object(Bucket=bucket, Key=key)
            client.delete_bucket(Bucket=bucket)
    checks["temporary_objects_cleaned"] = True
    print(json.dumps(checks))


if __name__ == "__main__":
    main()
