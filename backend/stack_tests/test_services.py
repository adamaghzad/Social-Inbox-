"""Each internal service, called directly on the Compose network."""
import httpx
import pytest
from .helpers import CRITICAL, EICAR, pdf_bytes, service

pytestmark = pytest.mark.stack
BODIES = {"risk": {"json": {"text": "Bonjour"}}, "spam": {"json": {"text": "Bonjour", "sender": "client@stack.test"}},
          "document": {"content": b"Bonjour", "headers": {"X-Document-Mime": "text/plain"}}}


def call(name, token=None, **kwargs):
    url, real_token, path = service(name)
    headers = dict(kwargs.pop("headers", {}))
    headers["Authorization"] = "Bearer " + (real_token if token is None else token)
    return httpx.post(url + path, headers=headers, timeout=120, **kwargs)


@pytest.mark.parametrize("name", ["risk", "spam", "document"])
def test_service_health_and_auth(name):
    url, _, _ = service(name)
    assert httpx.get(url + "/health/live", timeout=5).status_code == 200
    assert call(name, token="wrong-token", **BODIES[name]).status_code == 401


def test_document_service_extracts_pdf():
    response = call("document", content=pdf_bytes("STACK E2E 4242"), headers={"X-Document-Mime": "application/pdf"})
    assert response.status_code == 200, response.text
    assert "4242" in response.json()["text"]
    assert response.json()["provenance"]


def test_document_service_rejects_eicar():
    assert call("document", content=EICAR, headers={"X-Document-Mime": "text/plain"}).status_code == 422


def test_document_service_rejects_mime_mismatch():
    response = call("document", content=pdf_bytes("STACK E2E"), headers={"X-Document-Mime": "text/plain"})
    assert response.status_code == 422


def test_spam_service_flags_noreply():
    result = call("spam", json={"text": "Notification automatique", "sender": "noreply@stack.test"}).json()
    assert result["verdict"] == "automatic" and result["reply_allowed"] is False


def test_risk_service_flags_critical():
    assert call("risk", json={"text": CRITICAL}).json()["level"] == 3
