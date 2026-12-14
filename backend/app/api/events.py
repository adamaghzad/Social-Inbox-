import asyncio
import json
from fastapi import APIRouter, Depends, Request, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from .. import db as database
from ..models import Event, AuthSession, Membership, User, now, utc
from ..security import current

router = APIRouter(tags=["events"])


def read_events(org_id, session_id, after):
    with database.SessionLocal() as db:
        session = db.get(AuthSession, session_id)
        member = db.scalar(select(Membership).where(Membership.org_id == org_id, Membership.user_id == session.user_id, Membership.active.is_(True))) if session else None
        user = db.get(User, session.user_id) if session else None
        if not session or utc(session.expires_at) <= now() or not member or not user or not user.active:
            return None
        query = select(Event).where(Event.org_id == org_id, Event.id > after).order_by(Event.id).limit(100)
        rows = list(db.scalars(query))
        return [{"id": e.id, "kind": e.kind, "resource_id": e.resource_id if member.role != "reader" else ""} for e in rows]


def stream_identity(request):
    # Release the auth connection before streaming; a browser must not pin a pool slot.
    with database.SessionLocal() as db:
        p = current(request, db)
        return p.org_id, p.session.id


@router.get("/events")
async def events(request: Request, after: int = Query(0, ge=0)):
    org_id, session_id = await asyncio.to_thread(stream_identity, request)
    try:
        after = max(after, int(request.headers.get("last-event-id", "0")))
    except ValueError:
        pass
    async def stream():
        cursor = after
        yield "retry: 2000\n\n"
        while not await request.is_disconnected():
            rows = await asyncio.to_thread(read_events, org_id, session_id, cursor)
            if rows is None:
                yield 'event: session_expired\ndata: {}\n\n'
                return
            for row in rows:
                cursor = row["id"]
                yield f"id: {cursor}\nevent: update\ndata: {json.dumps(row)}\n\n"
            if not rows:
                yield ": heartbeat\n\n"
            await asyncio.sleep(1)
    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})
