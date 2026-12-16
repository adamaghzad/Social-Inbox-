"""Optional internal document-extraction service. Fail closed on scanning errors."""
import hmac
import os
import zipfile
from starlette.concurrency import run_in_threadpool
from fastapi import FastAPI, Header, HTTPException, Request
from ..providers.files import ClamAV, Extractor, FileFailure, detected_type

app = FastAPI(title='Social Inbox Document Service', docs_url=None, redoc_url=None, openapi_url=None)
MAX_BYTES = 20 * 1024 * 1024
OUTAGES = {'ocr_unavailable', 'transcription_unavailable'}
SUFFIX = {
    'text/plain': '.txt',
    'application/pdf': '.pdf',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document': '.docx',
    'image/png': '.png', 'image/jpeg': '.jpg', 'image/gif': '.gif',
    'audio/ogg': '.ogg', 'audio/wav': '.wav', 'audio/mpeg': '.mp3', 'audio/mp4': '.m4a',
}

@app.get('/health/live')
def live():
    return {'status':'ok'}

@app.post('/v1/extract')
async def extract(request: Request, authorization: str = Header(default=''), x_document_mime: str = Header(default='')):
    token = os.getenv('DOCUMENT_SERVICE_TOKEN', '')
    if len(token) < 32:
        raise HTTPException(503, 'Service not configured')
    if not hmac.compare_digest(authorization.encode(), ('Bearer ' + token).encode()):
        raise HTTPException(401, 'Unauthorized')
    if x_document_mime not in SUFFIX:
        raise HTTPException(415, 'Unsupported document type')
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_BYTES:
            raise HTTPException(413, 'Document too large')
        data.extend(chunk)
    if not data:
        raise HTTPException(422, 'Empty document')
    raw = bytes(data)
    try:
        scanned = await run_in_threadpool(ClamAV().scan, raw)
    except FileFailure:
        raise HTTPException(503, 'Antivirus unavailable') from None
    if scanned != 'clean':
        raise HTTPException(422, 'Document rejected')
    try:
        mime = await run_in_threadpool(detected_type, raw, 'document' + SUFFIX[x_document_mime])
        if mime != x_document_mime:
            raise HTTPException(422, 'Document type mismatch')
    except (FileFailure, ValueError, UnicodeError, OSError, zipfile.BadZipFile):
        raise HTTPException(422, 'Document invalid') from None
    try:
        text, provenance = await run_in_threadpool(Extractor().extract, raw, mime)
        return {'contract_version':'1', 'text':text, 'provenance':provenance}
    except FileFailure as exc:
        # Only missing OCR/transcription tooling is an outage; other failures describe the file itself.
        if str(exc) in OUTAGES:
            raise HTTPException(503, 'Extraction unavailable') from None
        raise HTTPException(422, 'Document rejected') from None
    except (ValueError, UnicodeError):
        raise HTTPException(422, 'Document invalid') from None
    except OSError:
        raise HTTPException(503, 'Extraction unavailable') from None
