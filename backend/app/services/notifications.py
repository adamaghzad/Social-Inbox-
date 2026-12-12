from datetime import timedelta
from sqlalchemy import select
from ..config import settings
from ..models import User, Membership, Notification, Message, now, utc
from ..providers.channels import ProviderFailure


def queue_alert(db, org_id, action, resource_id):
    from ..models import Message
    message = db.get(Message, resource_id)
    if not message or message.org_id != org_id or message.risk != 3:
        return
    admins = list(db.scalars(select(User).join(Membership, Membership.user_id == User.id).where(Membership.org_id == org_id,
        Membership.role == "admin", Membership.active.is_(True), User.active.is_(True))))
    channels = {"email": [u.email for u in admins], "sms": [u.phone for u in admins if u.phone]}
    for channel, recipients in channels.items():
        configured = bool(settings().smtp_host and settings().smtp_from) if channel == "email" else bool(settings().sms_gateway_url)
        for recipient in recipients or [""]:
            existing = db.scalar(select(Notification).where(Notification.org_id == org_id, Notification.kind == action,
                Notification.resource_id == resource_id, Notification.channel == channel, Notification.recipient == recipient))
            if not existing:
                db.add(Notification(org_id=org_id, kind=action, resource_id=resource_id, channel=channel, recipient=recipient,
                                    status="queued" if configured and recipient else "unconfigured"))


def send_alert(identity, factory, provider):
    from ..security import audit
    with factory.begin() as db:
        row = db.scalar(select(Notification).where(Notification.id == identity).with_for_update())
        if not row or row.status != "queued" or utc(row.next_attempt) > now():
            return
        row.status, row.attempts, row.next_attempt = "sending", row.attempts+1, now()
    with factory.begin() as db:
        row = db.scalar(select(Notification).where(Notification.id == identity).with_for_update())
        if row.status != "sending":
            return
        message = db.get(Message, row.resource_id)
        if not message or message.status in {"sent", "delivered", "erased", "rejected"}:
            row.status = "cancelled"
            return
        identity_column = User.email if row.channel == "email" else User.phone
        recipient = db.scalar(select(User).join(Membership, Membership.user_id == User.id).where(identity_column == row.recipient,
            User.active.is_(True), Membership.org_id == row.org_id, Membership.active.is_(True), Membership.role == "admin").with_for_update())
        if not recipient:
            row.status = "cancelled"
            return
        text = "Un message critique nécessite votre intervention. Ouvrez la boîte de validation : " + settings().public_url + "/inbox"
        try:
            provider.send(row.channel, row.recipient, text)
        except ProviderFailure as exc:
            row.status = "unknown" if exc.ambiguous else "queued" if exc.retryable and row.attempts < 5 else "failed"
            row.error = exc.code
            row.next_attempt = now()+timedelta(seconds=30*2**row.attempts)
            audit(db, row.org_id, None, "notification." + row.status, row.id, channel=row.channel, attempt=row.attempts)
            return
        row.status, row.error = "sent", None
        audit(db, row.org_id, None, "notification.sent", row.id, channel=row.channel, attempt=row.attempts)


def recover_alerts(db):
    for row in db.scalars(select(Notification).where(Notification.status == "sending", Notification.next_attempt < now()-timedelta(minutes=5)).with_for_update(skip_locked=True)):
        row.status, row.error = "unknown", "worker_interrupted_during_alert"
