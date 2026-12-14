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
