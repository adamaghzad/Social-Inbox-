"""Ephemeral, explicit browser fixture backed by the actual FastAPI app and migrations."""
import os
from pathlib import Path
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "backend"))
temporary = tempfile.TemporaryDirectory(prefix="social-inbox-browser-")
os.environ.update(SECRET_KEY="browser-fixture-key-only-123456789012345", DATABASE_URL="sqlite:///" + str(Path(temporary.name)/"inbox.db"),
                  PUBLIC_URL="http://127.0.0.1:3100", ENVIRONMENT="test", COOKIE_SECURE="false")
from alembic.config import Config
from alembic import command
config = Config(str(root/"backend/alembic.ini"))
config.set_main_option("script_location", str(root/"backend/migrations"))
command.upgrade(config, "head")
from app.seed import seed
from app.db import transaction
from app.models import User, Membership, Message, ExtractedRecord, Account, now
from app.security import passwords
from sqlalchemy import select
from datetime import timedelta

seed("browser@fixture.test", "Browser-fixture-password-123", demo=True)
with transaction() as db:
    user = db.scalar(select(User).where(User.email == "browser@fixture.test"))
    membership = db.scalar(select(Membership).where(Membership.user_id == user.id))
    senior = User(email="senior@browser.test", name="Senior fixture", password_hash=passwords.hash("Browser-fixture-password-123"))
    db.add(senior); db.flush()
    db.add(Membership(org_id=membership.org_id, user_id=senior.id, role="senior"))
    message = db.scalar(select(Message))
    db.add(ExtractedRecord(org_id=membership.org_id, kind="cv", message_id=message.id, dedup_key="browser-fixture", data={"name": "Candidate fixture", "school": "École exemple", "skills": ["Python"], "languages": ["Français"], "files": [], "availability": "2027-01"}, provenance={"fixture": True}, expires_at=now()+timedelta(days=365)))
    # This account only exists in the ephemeral browser DB; no worker/provider runs here.
    from app.providers.channels import Incoming
    from app.services.processing import ingest
    from app.services.workflow import create_draft
    account = db.scalar(select(Account).where(Account.org_id == membership.org_id, Account.channel == "whatsapp"))
    account.enabled = True
    account.config = {"approved_templates": [{"name": "bonjour_variable", "language": "fr", "text": "Bonjour {{1}}, votre référence est {{2}}.", "components": [],
        "parts": [{"type": "BODY", "text": "Bonjour {{1}}, votre référence est {{2}}."}]}]}
    template_message, _ = ingest(db, account, Incoming("browser-template", "browser-template-chat", "browser-template-chat", "Client modèle fixture", "Demande de suivi", now()-timedelta(days=2)))
    template_message.spam_verdict = "legitimate"
    create_draft(db, membership.org_id, template_message.id, user.id, "admin", text="Réponse manuelle initiale.")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="127.0.0.1", port=8765, log_level="warning", access_log=False)
