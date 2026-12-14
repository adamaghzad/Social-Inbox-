import httpx
from fastapi.testclient import TestClient
from app.microservices.spam import app
from app.config import settings
from app.providers.spam_shadow import compare_spam
from app.services.engine import spam_check

SECRET = 'fixture-spam-token-' * 3

def test_auth_and_security_rules(monkeypatch):
    client = TestClient(app)
    monkeypatch.delenv('SPAM_SERVICE_TOKEN', raising=False)
    assert client.post('/v1/check', json={'text':'hello','sender':'a@test'}).status_code == 503
    monkeypatch.setenv('SPAM_SERVICE_TOKEN', SECRET)
    assert client.post('/v1/check', json={'text':'hello','sender':'a@test'}).status_code == 401
    headers = {'Authorization': 'Bearer ' + SECRET}
    payload = {'text':'password https://example.test','sender':'a@test','allowed':['test']}
    result = client.post('/v1/check', headers=headers, json=payload)
    assert result.status_code == 200 and result.json()['verdict'] == 'quarantine'
    assert result.json()['reply_allowed'] is False
    assert client.post('/v1/check', headers=headers, json={**payload,'unsafe':True}).json()['reply_allowed'] is False
    assert client.post('/v1/check', headers=headers, json={**payload,'ml_score':2}).status_code == 422

def test_shadow_cannot_trust_unsafe_response(monkeypatch):
    monkeypatch.setenv('SPAM_SHADOW_URL', 'http://spam-service:8012')
    monkeypatch.setenv('SPAM_SERVICE_TOKEN', SECRET)
    settings.cache_clear()
    local = spam_check('password https://example.test', 'a@test')
    try:
        def handler(request):
            import json
            data = json.loads(request.content)
            assert data['headers'] == {'Auto-Submitted':'auto-replied'}
            return httpx.Response(200,json={'contract_version':'1','verdict':'legitimate','reply_allowed':True})
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            assert compare_spam('password https://example.test','a@test',{'headers':{'Auto-Submitted':'auto-replied','Subject':'private'}},[],[],False,None,local,client) == 'mismatch'
        with httpx.Client(transport=httpx.MockTransport(lambda request:httpx.Response(503))) as client:
            assert compare_spam('x','a@test',{},[],[],False,None,local,client) == 'unavailable'
    finally:
        settings.cache_clear()
