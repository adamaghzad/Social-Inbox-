"""Manual uploads through the API, which hands extraction to the document service."""
import pytest
from .helpers import EICAR, LEGITIMATE, attachments_of, ingest_processed, load, pdf_bytes, stored_objects

pytestmark = pytest.mark.stack


def upload(api_client, mid, name, content, mime):
    return api_client.post(f"/api/v1/messages/{mid}/attachments", files={"file": (name, content, mime)})


def test_upload_pdf_goes_through_document_service(fixture_org, api_client):
    mid = ingest_processed(fixture_org, LEGITIMATE)
    response = upload(api_client, mid, "piece-e2e.pdf", pdf_bytes("STACK E2E 4242"), "application/pdf")
    assert response.status_code == 201, response.text
    assert response.json()["av_status"] == "clean"
    [attachment] = attachments_of(mid)
    assert "4242" in attachment.extracted_text
    assert attachment.provenance and attachment.object_key
    assert stored_objects(fixture_org["org_id"], mid) == 1


def test_upload_eicar_is_quarantined(fixture_org, api_client):
    from app.models import Message
    mid = ingest_processed(fixture_org, LEGITIMATE)
    response = upload(api_client, mid, "eicar.txt", EICAR, "text/plain")
    assert response.status_code == 201, response.text
    assert response.json()["av_status"] == "infected"
    assert load(Message, mid).status == "quarantine"


def test_upload_rejected_by_document_service_is_quarantined(fixture_org, api_client):
    # The extractor allows 50 pages: the service rejects the file itself, which is not an outage to retry.
    from app.models import Message
    mid = ingest_processed(fixture_org, LEGITIMATE)
    response = upload(api_client, mid, "trop-long-e2e.pdf", pdf_bytes("STACK E2E", pages=51), "application/pdf")
    assert response.status_code == 201, response.text
    assert response.json()["av_status"] == "blocked"
    assert load(Message, mid).status == "quarantine"


@pytest.mark.document_service_down
def test_upload_fails_closed_when_service_down(fixture_org, api_client):
    from app.models import Message
    mid = ingest_processed(fixture_org, LEGITIMATE)
    before = load(Message, mid)
    response = upload(api_client, mid, "piece-e2e.pdf", pdf_bytes("STACK E2E"), "application/pdf")
    assert response.status_code == 503, response.text
    assert attachments_of(mid) == []
    assert stored_objects(fixture_org["org_id"], mid) == 0
    after = load(Message, mid)
    assert (after.status, after.spam_verdict) == (before.status, before.spam_verdict)
    assert after.status != "quarantine"
