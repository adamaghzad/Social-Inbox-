"""Runs last (file order): the whole suite must not have queued anything for delivery."""
import pytest

pytestmark = pytest.mark.stack


def test_nothing_was_sent(fixture_org):
    from sqlalchemy import func, select
    from app import db as database
    from app.models import Outbox
    with database.SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Outbox).where(Outbox.org_id == fixture_org["org_id"])) == 0
