from collections import Counter
from datetime import timedelta
from statistics import median
from sqlalchemy import select, func
from ..models import (Account, Conversation, Message, Attachment, Draft, Category, ExtractedRecord, Outbox, Feedback, CategorySuggestion, now, utc)
from ..services.engine import RISK_NAMES, SLA_MINUTES
from ..services.queries import category_predicate

STATUS = {"received": "Reçu", "awaiting_approval": "À valider", "approved": "Approuvé", "awaiting_second": "2e validation requise",
          "escalated": "Escaladé", "rejected": "Rejeté", "queued": "En file d’envoi", "sending": "Envoi en cours", "sent": "Envoyé", "delivered": "Délivré",
          "unknown": "Livraison inconnue", "failed": "Échec", "spam": "Spam", "quarantine": "Quarantaine"}
CHANNELS = {"email": ("Email", "E", "#334155"), "whatsapp": ("WhatsApp", "W", "#15803D"), "telegram": ("Telegram", "T", "#0369A1"), "facebook": ("Facebook", "f", "#1D4ED8")}


def message_view(db, message, role="agent"):
    account = db.get(Account, message.account_id)
    conv = db.get(Conversation, message.conversation_id)
    draft = db.scalar(select(Draft).where(Draft.org_id == message.org_id, Draft.message_id == message.id).order_by(Draft.version.desc()).limit(1))
    from ..services.workflow import sources_allowed
    permitted = not draft or sources_allowed(db, draft, role)
    files = list(db.scalars(select(Attachment).where(Attachment.org_id == message.org_id, Attachment.message_id == message.id)))
    outbox = db.scalar(select(Outbox).where(Outbox.org_id == message.org_id, Outbox.message_id == message.id, Outbox.status.in_(["sent", "delivered"])))
    remaining = max(0, int((utc(message.due_at) - now()).total_seconds()/60)) if message.due_at else 0
    target = SLA_MINUTES[message.risk]
    return {"id": message.id, "conversation_id": conv.id, "contact_id": conv.contact_id, "sender": message.sender_name, "contact": message.sender, "channel": account.channel,
            "time": utc(message.received_at).strftime("%H:%M"), "order": message.metadata_.get("subject"),
            "status": STATUS.get(message.status, message.status), "preview": message.text[:200], "text": message.text,
            "category": next((l["name"] for l in message.labels if l.get("verdict") == "sure"), "Non classé"),
            "risk": RISK_NAMES[max(message.risk, conv.risk)], "riskScore": round(100*max(message.risk, conv.risk)/3),
            "tags": [{"label": l["name"], "score": round(l["score"]*100)} for l in message.labels],
            "analysis": {"reasons": message.reasons + (["Traitement incomplet : " + message.processing_error] if message.processing_error else []),
                         "commitments": draft.commitments if draft and permitted else [], "sla": {"target": f"{target} min", "remaining": f"reste {remaining} min" if remaining else "Délai dépassé",
                         "pct": min(100, round(100*(1-remaining/target)))}, "required": ["Validation par un agent", "Validation par un agent", "Agent senior requis", "Deux validations, administrateur en second"][message.risk]},
            "draft": {"id": draft.id if draft else None, "version": draft.version if draft else 0, "confidence": round(draft.confidence*100) if draft else 0,
                      "origin": "manual" if draft and draft.author_id else "ai", "template": draft.template if draft and permitted else None,
                      "text": (draft.text if permitted else "Brouillon restreint : sources révoquées ou accès non autorisé.") if draft else "Aucun brouillon disponible. Rédigez une réponse manuelle.", "alt": "", "sources": [s["title"] for s in draft.sources] if draft and permitted else [],
                      "missing": draft.missing if draft and permitted else (["Accès aux sources restreint"] if not permitted else []), "status": draft.status if draft else "absent"},
            "attachments": [{"id": a.id, "type": "photo" if a.mime.startswith("image/") else "pdf", "name": a.filename,
                             "meta": f"{a.size} octets · {a.mime}", "extracted": a.extracted_text if a.av_status == "clean" else None, "av_status": a.av_status, "error": a.error} for a in files],
            "outgoing": [draft.text] if outbox and draft and permitted and draft.status == "sent" else [],
            "serviceWindowUntil": (utc(conv.last_inbound_at)+timedelta(hours=24)).isoformat(), "processingError": message.processing_error,
            "approvedTemplates": account.config.get("approved_templates", []) if account.channel == "whatsapp" else []}


def category_view(db, category):
    count = db.scalar(select(func.count()).select_from(Message).where(Message.org_id == category.org_id, category_predicate(db, category.id)))
    return {"id": category.id, "name": category.name, "version": category.version, "count": count, **category.definition, "risk": RISK_NAMES[category.definition.get("risk", 0)]}


def candidate_view(db, row):
    message = db.get(Message, row.message_id)
    account = db.get(Account, message.account_id) if message else None
    return {"id": row.id, **{key: row.data.get(key) or "" for key in ("name", "school", "formation", "type", "duration", "availability")},
            "name": row.data.get("name") or "Nom non extrait", "skills": row.data.get("skills", []), "languages": row.data.get("languages", []),
            "contact": row.data.get("email") or row.data.get("phone") or "", "files": row.data.get("files", []), "status": row.status,
            "channel": account.channel if account else "email", "message_id": row.message_id, "provenance": row.provenance}


def statistics(db, org_id):
    suggestion = db.scalar(select(CategorySuggestion).where(CategorySuggestion.org_id == org_id, CategorySuggestion.dismissed.is_(False), CategorySuggestion.category_id.is_(None)).order_by(CategorySuggestion.created_at.desc()).limit(1))
    messages = list(db.execute(select(Message.id, Message.risk, Message.received_at, Message.sent_at, Message.account_id, Message.due_at).where(Message.org_id == org_id, Message.received_at >= now()-timedelta(days=30))))
    accounts = {a.id: a for a in db.scalars(select(Account).where(Account.org_id == org_id))}
    drafts = list(db.scalars(select(Draft.status).where(Draft.org_id == org_id)))
    sent = [m for m in messages if m.sent_at]
    times = [(utc(m.sent_at)-utc(m.received_at)).total_seconds()/60 for m in sent]
    dist = Counter(m.risk for m in messages)
    days = Counter(utc(m.received_at).date().isoformat() for m in messages)
    return {"kpis": [{"label": "Messages reçus", "to": len(messages), "unit": "", "note": "30 derniers jours"},
                      {"label": "Première réponse", "to": round(median(times)) if times else 0, "unit": "min", "note": "Médiane mesurée" if times else "Aucune réponse mesurée"},
                      {"label": "Brouillons envoyés", "to": round(100*sum(status == "sent" for status in drafts)/len(drafts)) if drafts else 0, "unit": "%", "note": "Versions envoyées / versions créées"},
                      {"label": "Messages sensibles", "to": sum(m.risk >= 2 for m in messages), "unit": "", "note": "Élevé et critique"}],
            "channels": [{"name": name, "color": color, "value": sum(accounts[m.account_id].channel == channel for m in messages)} for channel, (name, _, color) in CHANNELS.items()],
            "days": [{"d": (now()-timedelta(days=i)).strftime("%d/%m"), "v": days.get((now()-timedelta(days=i)).date().isoformat(), 0)} for i in reversed(range(14))],
            "riskDist": [{"level": name, "pct": round(100*dist[i]/len(messages)) if messages else 0} for i, name in enumerate(RISK_NAMES)],
            "quality": [], "qualityNote": "Non évaluée : importer un jeu annoté indépendant et exécuter le protocole IA.",
            "delays": [{"level": name, "median": f"{median([(utc(m.sent_at)-utc(m.received_at)).total_seconds()/60 for m in sent if m.risk == i]):.0f} min" if any(m.risk == i for m in sent) else "—",
                        "target": f"{SLA_MINUTES[i]} min", "met": round(100*sum(utc(m.sent_at) <= utc(m.due_at) for m in sent if m.risk == i)/sum(m.risk == i for m in sent)) if any(m.risk == i for m in sent) else 0} for i, name in enumerate(RISK_NAMES)],
            "suggestion": {"id": suggestion.id, "count": len(suggestion.message_ids), "topic": suggestion.topic} if suggestion else {"count": 0, "topic": ""}}
