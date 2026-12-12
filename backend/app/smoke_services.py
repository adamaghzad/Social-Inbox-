"""Explicit local infrastructure smoke check. Uses synthetic content and no messaging provider."""
import json
import time
import uuid
import httpx
import pymupdf
from .providers.files import ClamAV, ObjectStore, Extractor
from .providers.ai import Ollama, ReplyOutput
from .config import settings


def main():
    checks = {}
    scanner, storage, extractor = ClamAV(), ObjectStore(), Extractor()
    checks["antivirus_clean"] = scanner.scan(b"Social Inbox infrastructure fixture") == "clean"
    eicar = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
    checks["antivirus_eicar"] = scanner.scan(eicar) == "infected"
    key, content = "smoke/"+str(uuid.uuid4()), b"synthetic-storage-smoke"
    try:
        storage.put(key, content, "text/plain")
        result = storage.client().get_object(Bucket=settings().s3_bucket, Key=key)
        checks["encrypted_storage_roundtrip"] = result["Body"].read() == content and result.get("ServerSideEncryption") == "AES256"
        url = storage.signed_url(key, "fixture.txt")
        with httpx.Client() as client:
            response = client.get(url)
            checks["signed_download"] = response.status_code == 200 and response.content == content
    finally:
        storage.delete(key)
    document = pymupdf.open(); page = document.new_page(width=600, height=200)
    page.insert_text((40, 100), "INVOICE 6000 MAD", fontsize=28)
    image = page.get_pixmap().tobytes("png")
    text, provenance = extractor.extract(image, "image/png")
    checks["ocr_real_tesseract"] = "6000" in text and bool(provenance)
    ai = Ollama()
    started = time.monotonic()
    vectors = ai.embed(["Quels sont vos horaires ?"])
    checks["bge_m3_dimensions"] = len(vectors[0]) == 1024
    checks["embedding_seconds"] = round(time.monotonic()-started, 3)
    print(json.dumps({"infrastructure": checks}), flush=True)
    started = time.monotonic()
    reply = ai.structured("Reply in French only, use source fixture-1, do not invent facts.", {"question": "Quels sont vos horaires ?", "sources": [{"id": "fixture-1", "text": "Ouvert de 9 h à 18 h."}]}, ReplyOutput)
    checks["ollama_structured_reply"] = reply.language == "fr" and reply.source_ids == ["fixture-1"]
    checks["generation_seconds"] = round(time.monotonic()-started, 3)
    print(json.dumps(checks))
    if not all(value for value in checks.values() if isinstance(value, bool)):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
