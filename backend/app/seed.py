"""Create real local users and versioned defaults. Demo records require --demo explicitly."""
import argparse
import os
from sqlalchemy import select
from .db import transaction
from .models import Organization, User, Membership, Category, CategoryVersion, Account, Message, now
from .security import passwords, encrypt, audit
from .providers.channels import Incoming
from .services.processing import ingest
from .services.workflow import create_draft

DEFAULTS = [
    ("Support", "Demandes d'assistance technique, problèmes et aide à l'utilisation.", 0, ["Mon accès ne fonctionne plus."]),
    ("Commande", "Suivi, modification ou renseignements concernant une commande.", 1, ["Où est ma commande ?"]),
    ("Facture", "Factures, devis, pièces comptables et demandes de facturation.", 1, ["Veuillez envoyer ma facture."]),
    ("Réclamation", "Réclamation client, remboursement, dommage, litige.", 2, ["Mon colis est cassé, je souhaite un remboursement."]),
    ("Vente", "Demande commerciale ou renseignement avant achat.", 1, ["Quel est le prix de votre offre ?"]),
    ("Question", "Questions générales, horaires et adresse de l'entreprise.", 0, ["Quels sont vos horaires ?"]),
    ("Demande de stage", "Candidature à un stage, PFE ou alternance avec parcours et CV.", 0, ["Je cherche un stage de fin d'études." ]),
]


def seed(email, password, name="Administrateur", organization="Social Inbox", demo=False):
    from .config import settings
    if len(password) < 12:
        raise ValueError("ADMIN_PASSWORD must contain at least 12 characters")
    with transaction() as db:
        existing = db.scalar(select(User).where(User.email == email.casefold()))
        if existing:
            return existing.id
        org = Organization(name=organization, retention_days=settings().retention_days)
        user = User(email=email.casefold(), name=name, password_hash=passwords.hash(password))
        db.add_all([org, user]); db.flush()
        db.add(Membership(org_id=org.id, user_id=user.id, role="admin"))
        for title, description, risk, examples in DEFAULTS:
            definition = {"desc": description, "risk": risk, "pos": examples, "neg": [], "kw": [], "attachments": ["PDF", "DOCX", "Image scannée"],
                          "actions": {"label": True, "assign": False, "extract": title == "Demande de stage", "draft": True, "notify": risk >= 2, "autosend": False}}
            cat = Category(org_id=org.id, name=title, version=1, definition=definition)
            db.add(cat); db.flush()
            db.add(CategoryVersion(org_id=org.id, category_id=cat.id, version=1, definition={"name": title, **definition}))
        audit(db, org.id, user.id, "organization.created", org.id)
        if demo:
            for channel, text, sender_name in [("email", "Mise en demeure concernant notre dossier.", "Cabinet exemple"),
                                               ("telegram", "Bonjour, quels sont vos horaires ?", "Client exemple"),
                                               ("whatsapp", "Mon colis est cassé. Je demande un remboursement.", "Client exemple"),
                                               ("facebook", "Je cherche un stage PFE, puis-je envoyer mon CV ?", "Candidat exemple")]:
                account = Account(org_id=org.id, channel=channel, name=channel + " — données de démonstration", external_id="demo-"+channel, enabled=False, credentials=encrypt({}))
                db.add(account); db.flush()
                message, _ = ingest(db, account, Incoming("demo-1", "demo-thread", "demo-client", sender_name, text, now()))
                message.spam_verdict, message.status, message.processing_error = "legitimate", "awaiting_approval", "Données de démonstration — canal désactivé"
                create_draft(db, org.id, message.id, user.id, "admin", text="Bonjour, votre demande sera examinée par notre équipe.")
                # Explicit fixtures must not be processed as live provider records.
                from .models import Job
                for job in db.scalars(select(Job).where(Job.org_id == org.id, Job.kind == "process")):
                    job.status = "done"
        return user.id


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", default="Administrateur")
    parser.add_argument("--organization", default="Social Inbox")
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args()
    password = os.environ.get("ADMIN_PASSWORD", "")
    if not password:
        parser.error("Set ADMIN_PASSWORD in the environment; passwords must not appear in command history")
    seed(args.email, password, args.name, args.organization, args.demo)
    print("Organization and user ready; existing passwords are never overwritten.")


if __name__ == "__main__":
    main()
