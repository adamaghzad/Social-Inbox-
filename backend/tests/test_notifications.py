from datetime import timedelta
import httpx
import pytest
from sqlalchemy import select
from app.config import settings
from app.models import Notification, Membership, User, now
from app.services.notifications import queue_alert, send_alert, recover_alerts
from app.providers.alerts import AlertProvider
from app.providers.channels import ProviderFailure


class FixtureAlert:
    def __init__(self, failure=None): self.calls, self.failure = [], failure
    def send(self, channel, recipient, text):
        self.calls.append((channel, recipient, text))
        if self.failure: raise self.failure


def test_unconfigured_critical_alerts_are_visible_and_deduplicated(factory, seeded, make_message):
    mid = make_message("Mise en demeure - private details")
    with factory.begin() as db:
        queue_alert(db, seeded["org"], "risk.alert", mid)
        rows = list(db.scalars(select(Notification)))
        assert len(rows) == 3
        assert all(row.status == "unconfigured" for row in rows)
        fixture = FixtureAlert()
    for row in rows:
        send_alert(row.id, factory, fixture)
    assert fixture.calls == []


@pytest.mark.parametrize("failure,status", [(None, "sent"), (ProviderFailure("unknown", ambiguous=True), "unknown"), (ProviderFailure("rate", retryable=True), "queued"), (ProviderFailure("denied"), "failed")])
def test_internal_alert_delivery_states_and_no_private_body(factory, seeded, make_message, monkeypatch, failure, status):
    monkeypatch.setattr(settings(), "smtp_host", "smtp.fixture")
    monkeypatch.setattr(settings(), "smtp_from", "alerts@fixture.test")
    make_message("Mise en demeure - private details")
    with factory() as db:
        identity = db.scalar(select(Notification.id).where(Notification.channel == "email"))
    provider = FixtureAlert(failure)
    send_alert(identity, factory, provider)
    send_alert(identity, factory, provider)
    assert len(provider.calls) == 1
    assert "private details" not in provider.calls[0][2]
    with factory() as db:
        assert db.get(Notification, identity).status == status


def test_revoked_admin_does_not_receive_alert_and_crash_is_unknown(factory, seeded, make_message, monkeypatch):
    monkeypatch.setattr(settings(), "smtp_host", "smtp.fixture")
    monkeypatch.setattr(settings(), "smtp_from", "alerts@fixture.test")
    make_message("avocat")
    with factory.begin() as db:
        row = db.scalar(select(Notification).where(Notification.channel == "email"))
        identity = row.id
        user = db.scalar(select(User).where(User.email == row.recipient))
        db.scalar(select(Membership).where(Membership.user_id == user.id)).active = False
    provider = FixtureAlert()
    send_alert(identity, factory, provider)
    assert not provider.calls
    with factory.begin() as db:
        row = db.get(Notification, identity)
        assert row.status == "cancelled"
        row.status, row.next_attempt = "sending", now()-timedelta(minutes=6)
        db.flush()
        recover_alerts(db)
        assert row.status == "unknown"


def test_real_smtp_and_sms_adapters_with_explicit_transport_fixtures(monkeypatch):
    cfg, sent = settings(), []
    for key, value in {"smtp_host": "smtp.fixture", "smtp_from": "alerts@fixture.test", "smtp_user": "fixture", "smtp_password": "fixture-password", "sms_gateway_url": "https://sms.fixture/send"}.items():
        monkeypatch.setattr(cfg, key, value)
    class SMTPFixture:
        def __init__(self, *args, **kwargs): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def starttls(self, **kwargs): sent.append("tls")
        def login(self, *args): sent.append("login")
        def send_message(self, message): sent.append(message["To"])
    import app.providers.alerts as alerts
    monkeypatch.setattr(alerts.smtplib, "SMTP", SMTPFixture)
    def sms(url, **kwargs):
        sent.append(kwargs["json"]["to"])
        return httpx.Response(200, json={"ok": True}, request=httpx.Request("POST", url))
    monkeypatch.setattr(alerts.httpx, "post", sms)
    AlertProvider().send("email", "admin@fixture.test", "Test internal alert")
    AlertProvider().send("sms", "+212600000000", "Test internal alert")
    assert sent == ["tls", "login", "admin@fixture.test", "+212600000000"]
