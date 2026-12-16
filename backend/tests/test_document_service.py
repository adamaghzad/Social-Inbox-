import httpx
from fastapi.testclient import TestClient
from app.microservices import documents
from app.config import settings
from app.providers.document_service import RemoteExtractor
from app.providers.files import FileFailure, get_extractor
import pytest

SECRET = 'fixture-doc-token-' * 3

class Scanner:
    verdict = 'clean'
    def scan(self, data): return self.verdict

class Extractor:
    calls = 0
    def extract(self, data, mime):
        type(self).calls += 1
        return data.decode(), [{'page': 1, 'text':data.decode()}]

def test_document_service_requires_auth_and_scan(monkeypatch):
    client = TestClient(documents.app)
    monkeypatch.delenv('DOCUMENT_SERVICE_TOKEN', raising=False)
    assert client.post('/v1/extract', content=b'hello').status_code == 503
    monkeypatch.setenv('DOCUMENT_SERVICE_TOKEN', SECRET)
    assert client.post('/v1/extract', content=b'hello').status_code == 401
    monkeypatch.setattr(documents, 'ClamAV', Scanner)
    monkeypatch.setattr(documents, 'Extractor', Extractor)
    headers = {'Authorization':'Bearer '+SECRET, 'X-Document-Mime':'text/plain'}
    Scanner.verdict = 'infected'; Extractor.calls = 0
    assert client.post('/v1/extract', content=b'hello', headers=headers).status_code == 422
    assert Extractor.calls == 0
    Scanner.verdict = 'clean'
    result = client.post('/v1/extract', content=b'hello', headers=headers)
    assert result.status_code == 200 and result.json()['text'] == 'hello'
    assert Extractor.calls == 1
    assert client.post('/v1/extract', content=b'hello', headers={**headers,'X-Document-Mime':'application/pdf'}).status_code == 422
    assert client.post('/v1/extract', content=b'x', headers={**headers,'X-Document-Mime':'application/x-executable'}).status_code == 415

def test_remote_extractor_fails_closed(monkeypatch):
    monkeypatch.setenv('DOCUMENT_SERVICE_URL', 'http://document-service:8013')
    monkeypatch.setenv('DOCUMENT_SERVICE_TOKEN', SECRET)
    settings.cache_clear()
    try:
        assert isinstance(get_extractor(), RemoteExtractor)
        with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,json={'contract_version':'1','text':'hello','provenance':[{'page':1,'text':'hello'}]}))) as client:
            text, sources = RemoteExtractor(client).extract(b'hello','text/plain')
            assert text == 'hello' and sources == [{'page':1,'text':'hello'}]
        with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(503))) as client:
            with pytest.raises(FileFailure): RemoteExtractor(client).extract(b'hello','text/plain')
        with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,json={'contract_version':'2','text':'x','provenance':[]}))) as client:
            with pytest.raises(FileFailure): RemoteExtractor(client).extract(b'hello','text/plain')
    finally:
        settings.cache_clear()

def test_unavailable_document_service_blocks_draft(factory, seeded, make_message, ai, monkeypatch):
    from sqlalchemy import select
    from app.models import Message, Attachment, Draft
    from app.services.processing import process_message
    from tests.test_processing import MemoryFiles, FileProvider
    monkeypatch.setenv('DOCUMENT_SERVICE_URL', 'http://document-service:8013')
    monkeypatch.setenv('DOCUMENT_SERVICE_TOKEN', SECRET)
    settings.cache_clear()
    try:
        mid = make_message(attachments=[{'filename':'cv.txt','mime':'text/plain','file_id':'fixture'}], legitimate=False)
        files = MemoryFiles()
        with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(503))) as client:
            with factory.begin() as db:
                process_message(db, seeded['org'], mid, ai, lambda _: FileProvider(b'safe text'), files, files, RemoteExtractor(client))
                message = db.get(Message, mid)
                attachment = db.scalar(select(Attachment).where(Attachment.message_id == mid))
                assert attachment.error == 'document_service_unavailable'
                assert message.processing_error == 'document_extraction_requires_manual_review'
                assert message.risk >= 2
                assert db.scalar(select(Draft).where(Draft.message_id == mid)) is None
    finally:
        settings.cache_clear()

class RecordingStorage:
    def __init__(self): self.keys = []
    def put(self, key, data, mime): self.keys.append(key)

class FailingExtractor:
    def __init__(self, code): self.code = code
    def extract(self, data, mime): raise FileFailure(self.code)

def upload_with(api, mid, extractor, storage):
    from app.main import app
    from app.providers.files import get_scanner, get_storage
    app.dependency_overrides[get_scanner] = lambda: Scanner()
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_extractor] = lambda: extractor
    Scanner.verdict = 'clean'
    try:
        return api.post(f'/api/v1/messages/{mid}/attachments', files={'file': ('note.txt', b'hello', 'text/plain')})
    finally:
        for dependency in (get_scanner, get_storage, get_extractor):
            app.dependency_overrides.pop(dependency, None)

def test_upload_returns_503_when_document_service_unavailable(api, factory, make_message):
    from sqlalchemy import select
    from app.models import Attachment, Message
    mid = make_message()
    storage = RecordingStorage()
    response = upload_with(api, mid, FailingExtractor('document_service_unavailable'), storage)
    assert response.status_code == 503
    assert storage.keys == []
    with factory() as db:
        assert db.scalar(select(Attachment).where(Attachment.message_id == mid)) is None
        assert db.get(Message, mid).status == 'awaiting_approval'

def test_upload_unsafe_file_still_quarantines(api, factory, make_message):
    from app.models import Message
    mid = make_message()
    response = upload_with(api, mid, FailingExtractor('unsupported_file_signature'), RecordingStorage())
    assert response.status_code == 201 and response.json()['av_status'] == 'blocked'
    with factory() as db:
        assert db.get(Message, mid).status == 'quarantine'
