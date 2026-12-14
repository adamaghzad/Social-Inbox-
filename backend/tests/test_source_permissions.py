import pytest
from fastapi import HTTPException
from sqlalchemy import select
from app.models import Message, KnowledgeDocument, KnowledgeChunk, Draft
from app.services.workflow import create_draft, approve_draft
from app.api.presenters import message_view
from .test_processing import add_knowledge


def test_private_knowledge_cannot_leak_through_generated_draft(factory, seeded, actor, make_message, ai):
    mid = make_message()
    with factory.begin() as db:
        doc = add_knowledge(db, seeded["org"], roles=["admin"])
        p = actor(db)
        draft = create_draft(db, p.org_id, mid, p.user.id, p.role, ai=ai)
        agent_view = message_view(db, db.get(Message, mid), "agent")
        assert "restreint" in agent_view["draft"]["text"]
        assert agent_view["draft"]["sources"] == []
        assert "9 h à 18 h" in message_view(db, db.get(Message, mid), "admin")["draft"]["text"]
        with pytest.raises(HTTPException):
            approve_draft(db, actor(db, "agent"), draft.id, draft.version)
        doc.approved = False
        db.flush()
        with pytest.raises(HTTPException):
            approve_draft(db, p, draft.id, draft.version)


def test_revoking_source_after_approval_cancels_queued_delivery(factory, seeded, actor, make_message, ai):
    from app.services.workflow import request_send
    from app.services.delivery import deliver
    from app.models import Outbox
    from .test_workflow import RecordingProvider
    mid = make_message()
    with factory.begin() as db:
        doc = add_knowledge(db, seeded["org"])
        p = actor(db)
        draft = create_draft(db, p.org_id, mid, p.user.id, p.role, ai=ai)
        approve_draft(db, p, draft.id, draft.version)
        identity = request_send(db, p, draft.id, draft.version).id
        doc_id = doc.id
    with factory.begin() as db:
        db.get(KnowledgeDocument, doc_id).approved = False
    provider = RecordingProvider()
    deliver(identity, factory, lambda _: provider)
    assert provider.calls == []
    with factory() as db:
        assert db.get(Outbox, identity).status == "cancelled"
