import httpx
from fastapi.testclient import TestClient
from app.microservices.risk import app
from app.config import settings
from app.providers.risk_shadow import compare_risk

SECRET = 'fixture-risk-token-' * 3

def test_risk_service_auth_and_rules(monkeypatch):
    client = TestClient(app)
    monkeypatch.delenv('RISK_SERVICE_TOKEN', raising=False)
    assert client.post('/v1/assess', json={'text':'avocat'}).status_code == 503
    monkeypatch.setenv('RISK_SERVICE_TOKEN', SECRET)
    assert client.post('/v1/assess', json={'text':'avocat'}).status_code == 401
    headers = {'Authorization':'Bearer '+SECRET}
    assert client.post('/v1/assess', headers=headers, json={'text':'avocat'}).json()['level'] == 3
    assert client.post('/v1/assess', headers=headers, json={'text':'bonjour','rules':[{'kind':'vip','minimum':2}], 'vip':True}).json()['level'] == 2
    assert client.post('/v1/assess', headers=headers, json={'text':'bonjour','rules':[{'kind':'amount_gt','minimum':2}]}).status_code == 422
    assert client.post('/v1/assess', headers=headers, json={'text':'x'*100001}).status_code == 422

def test_shadow_comparison_does_not_trust_remote(monkeypatch):
    monkeypatch.setenv('RISK_SHADOW_URL', 'http://risk-service:8011')
    monkeypatch.setenv('RISK_SERVICE_TOKEN', SECRET)
    settings.cache_clear()
    try:
        with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, json={'contract_version':'1','level':0}))) as client:
            assert compare_risk('avocat', [], False, client) == 'mismatch'
        with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, json={'contract_version':'1','level':3}))) as client:
            assert compare_risk('avocat', [], False, client) == 'matched'
        with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(503))) as client:
            assert compare_risk('avocat', [], False, client) == 'unavailable'
        with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, json={'contract_version':'2','level':3}))) as client:
            assert compare_risk('avocat', [], False, client) == 'invalid_response'
    finally:
        settings.cache_clear()
