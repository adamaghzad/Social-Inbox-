import json
from datetime import timedelta
import httpx
import pytest
from sqlalchemy import select
from app.models import Account, Message, Conversation, Draft, Outbox
from app.providers.channels import ChannelProvider
from app.services.templates import normalize_template, render_template, matches_template
from app.services.delivery import deliver
from app.services.workflow import create_template_draft, approve_draft, request_send
from .test_providers import account


def definition():
    return normalize_template({"name": "follow_up", "language": "fr", "status": "APPROVED", "components": [
        {"type": "HEADER", "format": "TEXT", "text": "Dossier {{1}}"},
        {"type": "BODY", "text": "Bonjour {{1}}, remboursement de {{2}}."},
        {"type": "FOOTER", "text": "Service clientèle"},
    ]})


def test_template_renders_all_visible_text_and_exact_provider_components():
    rendered = render_template(definition(), {"header": ["D123"], "body": ["Sanae", "6 000 MAD"]})
    assert rendered["text"] == "Dossier D123\n\nBonjour Sanae, remboursement de 6 000 MAD.\n\nService clientèle"
    assert rendered["components"] == [
        {"type": "header", "parameters": [{"type": "text", "text": "D123"}]},
        {"type": "body", "parameters": [{"type": "text", "text": "Sanae"}, {"type": "text", "text": "6 000 MAD"}]},
    ]
    assert matches_template([definition()], rendered)
    assert not matches_template([definition()], {**rendered, "text": "Unapproved replacement"})
    assert not matches_template([definition()], {**rendered, "components": [{"type": "button", "parameters": []}]})


@pytest.mark.parametrize("parameters", [{}, {"body": ["Sanae"]}, {"header": ["x"], "body": ["", "1"]},
    {"header": ["x"], "body": ["{{1}}", "1"]}, {"header": ["x"], "body": ["Sanae\nInjection", "1"]},
    {"header": ["x"*100], "body": ["Sanae", "1"]}])
def test_template_rejects_missing_extra_or_ambiguous_values(parameters):
    with pytest.raises(ValueError): render_template(definition(), parameters)


@pytest.mark.parametrize("component", [
    {"type": "HEADER", "format": "IMAGE", "text": "ignored"},
    {"type": "BUTTONS", "text": "hidden button"},
    {"type": "FOOTER", "text": "hidden {{1}}"},
    {"type": "HEADER", "text": "skipped {{2}}"},
    {"type": "HEADER", "text": "named {{client}}"},
])
def test_unsupported_components_are_not_silently_omitted(component):
    assert normalize_template({"name": "x", "language": "fr", "status": "APPROVED", "components": [
        {"type": "BODY", "text": "Bonjour"}, component]}) is None


def test_provider_sync_and_send_variable_template_http_contract():
    seen = []
    raw = {"name": "hello", "language": "fr", "status": "APPROVED", "components": [{"type": "BODY", "text": "Bonjour {{1}}"}]}
    def transport(request):
        seen.append(request)
        if request.method == "GET": return httpx.Response(200, json={"data": [raw, {**raw, "status": "REJECTED"}]})
        return httpx.Response(200, json={"messages": [{"id": "fixture-template-delivery"}]})
    connected = account("whatsapp")
    connected.config = {"waba_id": "business-fixture"}
    provider = ChannelProvider(connected, httpx.Client(transport=httpx.MockTransport(transport)))
    templates = provider.approved_templates()
    rendered = render_template(templates[0], {"body": ["Sanae"]})
    assert provider.send("212600000000", rendered["text"], "key", template=rendered) == "fixture-template-delivery"
    assert json.loads(seen[-1].content)["template"] == {"name": "hello", "language": {"code": "fr"}, "components": rendered["components"]}


def test_template_api_scopes_renders_and_rechecks_risk(api, factory, seeded, make_message):
    mid = make_message(channel="whatsapp")
    with factory.begin() as db:
        db.get(Account, seeded["accounts"]["whatsapp"]).config = {"approved_templates": [definition()]}
    payload = {"name": "follow_up", "language": "fr", "parameters": {"header": ["D123"], "body": ["Sanae", "6 000 MAD"]}}
    api.login_as("outsider")
    assert api.post(f"/api/v1/messages/{mid}/template-drafts", json=payload).status_code == 404
    api.login_as("admin")
    response = api.post(f"/api/v1/messages/{mid}/template-drafts", json=payload)
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["message"]["risk"] == "Élevé"
    assert data["message"]["draft"]["template"]["text"] == data["message"]["draft"]["text"]
    api.login_as("agent")
    assert api.post(f"/api/v1/drafts/{data['id']}/approve", json={"version": data["version"]}).status_code == 403


@pytest.mark.parametrize("changed", [False, True])
def test_template_delivery_requires_fresh_approval_and_unchanged_parameters(factory, seeded, actor, make_message, changed):
    mid = make_message(channel="whatsapp")
    with factory.begin() as db:
        p = actor(db)
        message = db.get(Message, mid)
        db.get(Conversation, message.conversation_id).last_inbound_at -= timedelta(days=2)
        db.get(Account, message.account_id).config = {"approved_templates": [definition()]}
        draft = create_template_draft(db, p, mid, "follow_up", "fr", {"header": ["D123"], "body": ["Sanae", "6000 MAD"]})
        approve_draft(db, p, draft.id, draft.version)
        identity = request_send(db, p, draft.id, draft.version).id
    calls = []
    class Provider:
        def approved_templates(self):
            return [] if changed else [definition()]
        def send(self, *args, **kwargs):
            calls.append(kwargs["template"])
            return "fixture-delivered"
    deliver(identity, factory, lambda _: Provider())
    with factory() as db:
        row = db.get(Outbox, identity)
        assert row.status == ("failed" if changed else "sent")
        assert bool(calls) is not changed


def test_changed_parameter_requires_a_new_draft_and_new_approval(factory, seeded, actor, make_message):
    mid = make_message(channel="whatsapp")
    with factory.begin() as db:
        p = actor(db)
        db.get(Account, seeded["accounts"]["whatsapp"]).config = {"approved_templates": [definition()]}
        old = create_template_draft(db, p, mid, "follow_up", "fr", {"header": ["D1"], "body": ["Sanae", "6000 MAD"]})
        approve_draft(db, p, old.id, old.version)
        new = create_template_draft(db, p, mid, "follow_up", "fr", {"header": ["D2"], "body": ["Sanae", "6000 MAD"]})
        assert new.version == old.version+1 and old.status == "superseded"
        from fastapi import HTTPException
        with pytest.raises(HTTPException): request_send(db, p, new.id, new.version)


def test_tampered_outbox_parameters_never_reach_provider(factory, seeded, actor, make_message):
    mid = make_message(channel="whatsapp")
    with factory.begin() as db:
        p = actor(db)
        db.get(Account, seeded["accounts"]["whatsapp"]).config = {"approved_templates": [definition()]}
        draft = create_template_draft(db, p, mid, "follow_up", "fr", {"header": ["D1"], "body": ["Sanae", "6000 MAD"]})
        approve_draft(db, p, draft.id, draft.version)
        row = request_send(db, p, draft.id, draft.version)
        row.template = {**row.template, "components": []}
        identity = row.id
    def forbidden(_): raise AssertionError("Provider must not be contacted")
    deliver(identity, factory, forbidden)
    with factory() as db:
        assert db.get(Outbox, identity).status == "cancelled"


def test_privacy_erasure_removes_template_parameters(factory, seeded, actor, make_message):
    from app.services.retention import erase
    from .test_processing import MemoryFiles
    mid = make_message(channel="whatsapp")
    with factory.begin() as db:
        p = actor(db)
        db.get(Account, seeded["accounts"]["whatsapp"]).config = {"approved_templates": [definition()]}
        draft = create_template_draft(db, p, mid, "follow_up", "fr", {"header": ["D1"], "body": ["Personal name", "6000 MAD"]})
        erase(db, db.get(Message, mid), MemoryFiles())
    with factory() as db:
        assert db.get(Draft, draft.id).template is None
