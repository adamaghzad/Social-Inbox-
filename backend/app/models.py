"""Tenant-scoped relational records; immutable snapshots preserve decision history."""
import uuid
from datetime import datetime, timezone
from sqlalchemy import (JSON, Boolean, DateTime, Float, ForeignKey, ForeignKeyConstraint,
                        Index, Integer, String, Text, UniqueConstraint, event)
from sqlalchemy.orm import Mapped, mapped_column
from pgvector.sqlalchemy import Vector
from .db import Base


def uid():
    return str(uuid.uuid4())


def now():
    return datetime.now(timezone.utc)


def utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


class Identity:
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Tenant(Identity):
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)


class Organization(Identity, Base):
    __tablename__ = "organizations"
    name: Mapped[str] = mapped_column(String(200))
    retention_days: Mapped[int] = mapped_column(default=365)
    settings: Mapped[dict] = mapped_column(JSON, default=dict)


class User(Identity, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(default=True)
    totp_secret: Mapped[str | None] = mapped_column(Text)
    totp_enabled: Mapped[bool] = mapped_column(default=False)
    totp_last_step: Mapped[int] = mapped_column(default=0)
    phone: Mapped[str | None] = mapped_column(String(30))


class Membership(Tenant, Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("org_id", "user_id"),)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    role: Mapped[str] = mapped_column(String(20))
    active: Mapped[bool] = mapped_column(default=True)


class AuthSession(Tenant, Base):
    __tablename__ = "auth_sessions"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RateLimit(Identity, Base):
    __tablename__ = "rate_limits"
    key: Mapped[str] = mapped_column(String(64), unique=True)
    count: Mapped[int] = mapped_column(default=0)
    reset_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Account(Tenant, Base):
    __tablename__ = "connected_accounts"
    __table_args__ = (UniqueConstraint("id", "org_id"), UniqueConstraint("org_id", "channel", "external_id"))
    channel: Mapped[str] = mapped_column(String(20))
    external_id: Mapped[str] = mapped_column(String(254))
    name: Mapped[str] = mapped_column(String(200))
    enabled: Mapped[bool] = mapped_column(default=True)
    credentials: Mapped[str] = mapped_column(Text)
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    sync_cursor: Mapped[str | None] = mapped_column(Text)
    last_error: Mapped[str | None] = mapped_column(String(100))
    identity_verified: Mapped[bool] = mapped_column(default=False)


class Contact(Tenant, Base):
    __tablename__ = "contacts"
    __table_args__ = (UniqueConstraint("org_id", "account_id", "external_id"), UniqueConstraint("id", "org_id"),
                     ForeignKeyConstraint(["account_id", "org_id"], ["connected_accounts.id", "connected_accounts.org_id"]))
    account_id: Mapped[str] = mapped_column(String(36))
    external_id: Mapped[str] = mapped_column(String(254))
    name: Mapped[str] = mapped_column(String(200))
    vip: Mapped[bool] = mapped_column(default=False)


class Conversation(Tenant, Base):
    __tablename__ = "conversations"
    __table_args__ = (UniqueConstraint("id", "org_id"), UniqueConstraint("org_id", "account_id", "thread_id"),
                     ForeignKeyConstraint(["account_id", "org_id"], ["connected_accounts.id", "connected_accounts.org_id"]),
                     ForeignKeyConstraint(["contact_id", "org_id"], ["contacts.id", "contacts.org_id"]))
    account_id: Mapped[str] = mapped_column(String(36))
    contact_id: Mapped[str] = mapped_column(String(36))
    thread_id: Mapped[str] = mapped_column(String(254))
    risk: Mapped[int] = mapped_column(default=0)
    last_inbound_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    assigned_to: Mapped[str | None] = mapped_column(ForeignKey("users.id"))


class Message(Tenant, Base):
    __tablename__ = "messages"
    __table_args__ = (UniqueConstraint("id", "org_id"), UniqueConstraint("org_id", "account_id", "provider_id"),
                     ForeignKeyConstraint(["account_id", "org_id"], ["connected_accounts.id", "connected_accounts.org_id"]),
                     ForeignKeyConstraint(["conversation_id", "org_id"], ["conversations.id", "conversations.org_id"]))
    account_id: Mapped[str] = mapped_column(String(36))
    conversation_id: Mapped[str] = mapped_column(String(36), index=True)
    provider_id: Mapped[str] = mapped_column(String(254))
    sender: Mapped[str] = mapped_column(String(254))
    sender_name: Mapped[str] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(String(20), default="fr")
    status: Mapped[str] = mapped_column(String(40), default="received", index=True)
    spam_verdict: Mapped[str] = mapped_column(String(20), default="pending")
    spam_score: Mapped[float] = mapped_column(default=0.0)
    risk: Mapped[int] = mapped_column(default=0)
    priority: Mapped[float] = mapped_column(default=0.0)
    category_revision: Mapped[int] = mapped_column(default=0)
    labels: Mapped[list] = mapped_column(JSON, default=list)
    reasons: Mapped[list] = mapped_column(JSON, default=list)
    metadata_: Mapped[dict] = mapped_column("metadata", JSON, default=dict)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processing_error: Mapped[str | None] = mapped_column(String(100))


class Attachment(Tenant, Base):
    __tablename__ = "attachments"
    __table_args__ = (UniqueConstraint("id", "org_id"),
                     ForeignKeyConstraint(["message_id", "org_id"], ["messages.id", "messages.org_id"]))
    message_id: Mapped[str] = mapped_column(String(36), index=True)
    filename: Mapped[str] = mapped_column(String(254))
    mime: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(default=0)
    sha256: Mapped[str | None] = mapped_column(String(64))
    object_key: Mapped[str | None] = mapped_column(Text)
    av_status: Mapped[str] = mapped_column(String(30), default="pending")
    extracted_text: Mapped[str | None] = mapped_column(Text)
    provenance: Mapped[list] = mapped_column(JSON, default=list)
    provider_ref: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(String(100))


class Category(Tenant, Base):
    __tablename__ = "categories"
    __table_args__ = (UniqueConstraint("id", "org_id"), UniqueConstraint("org_id", "name"))
    name: Mapped[str] = mapped_column(String(100))
    version: Mapped[int] = mapped_column(default=1)
    definition: Mapped[dict] = mapped_column(JSON)
    archived: Mapped[bool] = mapped_column(default=False)


class CategoryVersion(Tenant, Base):
    __tablename__ = "category_versions"
    __table_args__ = (UniqueConstraint("org_id", "category_id", "version"),
                     ForeignKeyConstraint(["category_id", "org_id"], ["categories.id", "categories.org_id"]))
    category_id: Mapped[str] = mapped_column(String(36))
    version: Mapped[int] = mapped_column(Integer)
    definition: Mapped[dict] = mapped_column(JSON)


class Example(Tenant, Base):
    __tablename__ = "examples"
    __table_args__ = (ForeignKeyConstraint(["category_id", "org_id"], ["categories.id", "categories.org_id"]),)
    category_id: Mapped[str] = mapped_column(String(36))
    text: Mapped[str] = mapped_column(Text)
    positive: Mapped[bool] = mapped_column(Boolean)
    message_id: Mapped[str | None] = mapped_column(String(36), index=True)


class Embedding(Tenant, Base):
    __tablename__ = "embeddings"
    __table_args__ = (UniqueConstraint("org_id", "content_hash", "model"),)
    content_hash: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(100))
    vector: Mapped[list] = mapped_column(JSON().with_variant(Vector(1024), "postgresql"))


class Analysis(Tenant, Base):
    __tablename__ = "message_analysis"
    __table_args__ = (ForeignKeyConstraint(["message_id", "org_id"], ["messages.id", "messages.org_id"]),)
    message_id: Mapped[str] = mapped_column(String(36), index=True)
    result: Mapped[dict] = mapped_column(JSON)
    model: Mapped[str] = mapped_column(String(100))


class RiskRule(Tenant, Base):
    __tablename__ = "risk_rules"
    condition: Mapped[str] = mapped_column(String(500))
    kind: Mapped[str] = mapped_column(String(30), default="keywords")
    terms: Mapped[list] = mapped_column(JSON, default=list)
    minimum: Mapped[int] = mapped_column(Integer)
    enabled: Mapped[bool] = mapped_column(default=True)
    version: Mapped[int] = mapped_column(default=1)


class ListEntry(Tenant, Base):
    __tablename__ = "sender_lists"
    __table_args__ = (UniqueConstraint("org_id", "kind", "value"),)
    kind: Mapped[str] = mapped_column(String(20))
    value: Mapped[str] = mapped_column(String(254))


class KnowledgeDocument(Tenant, Base):
    __tablename__ = "knowledge_documents"
    __table_args__ = (UniqueConstraint("id", "org_id"),)
    title: Mapped[str] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)
    approved: Mapped[bool] = mapped_column(default=False)
    version: Mapped[int] = mapped_column(default=1)
    roles: Mapped[list] = mapped_column(JSON, default=lambda: ["agent", "senior", "admin"])


class KnowledgeChunk(Tenant, Base):
    __tablename__ = "knowledge_chunks"
    __table_args__ = (ForeignKeyConstraint(["document_id", "org_id"], ["knowledge_documents.id", "knowledge_documents.org_id"]),)
    document_id: Mapped[str] = mapped_column(String(36))
    text: Mapped[str] = mapped_column(Text)
    ordinal: Mapped[int] = mapped_column(Integer)
    version: Mapped[int] = mapped_column(Integer)
    embedding: Mapped[list | None] = mapped_column(JSON().with_variant(Vector(1024), "postgresql"))
    model: Mapped[str | None] = mapped_column(String(100))


class Draft(Tenant, Base):
    __tablename__ = "drafts"
    __table_args__ = (UniqueConstraint("id", "org_id"), UniqueConstraint("org_id", "message_id", "version"),
                     ForeignKeyConstraint(["message_id", "org_id"], ["messages.id", "messages.org_id"]))
    message_id: Mapped[str] = mapped_column(String(36), index=True)
    version: Mapped[int] = mapped_column(default=1)
    text: Mapped[str] = mapped_column(Text)
    sources: Mapped[list] = mapped_column(JSON, default=list)
    missing: Mapped[list] = mapped_column(JSON, default=list)
    commitments: Mapped[list] = mapped_column(JSON, default=list)
    confidence: Mapped[float] = mapped_column(default=0.0)
    language: Mapped[str] = mapped_column(String(20), default="fr")
    status: Mapped[str] = mapped_column(String(30), default="ready")
    author_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    template: Mapped[dict | None] = mapped_column(JSON)


class Approval(Tenant, Base):
    __tablename__ = "approvals"
    __table_args__ = (UniqueConstraint("org_id", "draft_id", "version", "user_id"),
                     ForeignKeyConstraint(["draft_id", "org_id"], ["drafts.id", "drafts.org_id"]))
    draft_id: Mapped[str] = mapped_column(String(36))
    version: Mapped[int] = mapped_column(Integer)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    role: Mapped[str] = mapped_column(String(20))
    risk: Mapped[int] = mapped_column(Integer)
    position: Mapped[int] = mapped_column(Integer)
    text_hash: Mapped[str] = mapped_column(String(64))
    final_text: Mapped[str] = mapped_column(Text)


class Outbox(Tenant, Base):
    __tablename__ = "outbox"
    __table_args__ = (UniqueConstraint("org_id", "message_id"), UniqueConstraint("idempotency_key"),
                     ForeignKeyConstraint(["message_id", "org_id"], ["messages.id", "messages.org_id"]),
                     ForeignKeyConstraint(["draft_id", "org_id"], ["drafts.id", "drafts.org_id"]))
    message_id: Mapped[str] = mapped_column(String(36))
    draft_id: Mapped[str] = mapped_column(String(36))
    version: Mapped[int] = mapped_column(Integer)
    requested_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    recipient: Mapped[str] = mapped_column(String(254))
    idempotency_key: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(30), default="queued", index=True)
    attempts: Mapped[int] = mapped_column(default=0)
    next_attempt: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    provider_id: Mapped[str | None] = mapped_column(String(254))
    error: Mapped[str | None] = mapped_column(String(100))
    template: Mapped[dict | None] = mapped_column(JSON)


class Job(Tenant, Base):
    __tablename__ = "jobs"
    __table_args__ = (UniqueConstraint("id", "org_id"),)
    kind: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(30), default="queued", index=True)
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    total: Mapped[int] = mapped_column(default=0)
    processed: Mapped[int] = mapped_column(default=0)
    counters: Mapped[dict] = mapped_column(JSON, default=dict)
    cancel_requested: Mapped[bool] = mapped_column(default=False)
    attempts: Mapped[int] = mapped_column(default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    error: Mapped[str | None] = mapped_column(String(100))


class JobItem(Tenant, Base):
    __tablename__ = "job_items"
    __table_args__ = (UniqueConstraint("org_id", "job_id", "message_id"),
                     ForeignKeyConstraint(["job_id", "org_id"], ["jobs.id", "jobs.org_id"]),
                     ForeignKeyConstraint(["message_id", "org_id"], ["messages.id", "messages.org_id"]))
    job_id: Mapped[str] = mapped_column(String(36))
    message_id: Mapped[str] = mapped_column(String(36))
    score: Mapped[float] = mapped_column(Float)
    verdict: Mapped[str] = mapped_column(String(20))
    before: Mapped[list] = mapped_column(JSON)
    revision: Mapped[int] = mapped_column(Integer)
    applied_revision: Mapped[int | None] = mapped_column(Integer)
    rolled_back: Mapped[bool] = mapped_column(default=False)
    extraction_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)


class ExtractedRecord(Tenant, Base):
    __tablename__ = "extracted_records"
    __table_args__ = (UniqueConstraint("org_id", "kind", "dedup_key"),)
    kind: Mapped[str] = mapped_column(String(30))
    message_id: Mapped[str] = mapped_column(String(36))
    attachment_id: Mapped[str | None] = mapped_column(String(36))
    dedup_key: Mapped[str] = mapped_column(String(100))
    data: Mapped[dict] = mapped_column(JSON)
    provenance: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(30), default="Nouveau")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Feedback(Tenant, Base):
    __tablename__ = "feedback"
    message_id: Mapped[str] = mapped_column(String(36))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(40))
    data: Mapped[dict] = mapped_column(JSON)


class AuditLog(Tenant, Base):
    __tablename__ = "audit_logs"
    actor_id: Mapped[str | None] = mapped_column(String(36))
    action: Mapped[str] = mapped_column(String(60))
    resource_id: Mapped[str] = mapped_column(String(100))
    details: Mapped[dict] = mapped_column(JSON, default=dict)


class Event(Base):
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    resource_id: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class CategorySuggestion(Tenant, Base):
    __tablename__ = "category_suggestions"
    topic: Mapped[str] = mapped_column(String(200))
    keywords: Mapped[list] = mapped_column(JSON)
    message_ids: Mapped[list] = mapped_column(JSON)
    dismissed: Mapped[bool] = mapped_column(default=False)
    category_id: Mapped[str | None] = mapped_column(String(36))


class Notification(Tenant, Base):
    __tablename__ = "notification_outbox"
    __table_args__ = (UniqueConstraint("org_id", "kind", "resource_id", "channel", "recipient"),)
    kind: Mapped[str] = mapped_column(String(40))
    resource_id: Mapped[str] = mapped_column(String(100))
    channel: Mapped[str] = mapped_column(String(10))
    recipient: Mapped[str] = mapped_column(String(254))
    status: Mapped[str] = mapped_column(String(30), default="queued", index=True)
    attempts: Mapped[int] = mapped_column(default=0)
    next_attempt: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    error: Mapped[str | None] = mapped_column(String(100))


def immutable(_, __, ___):
    raise ValueError("immutable record")


for immutable_model in (AuditLog, CategoryVersion, Approval):
    event.listen(immutable_model, "before_update", immutable)
    event.listen(immutable_model, "before_delete", immutable)

Index("ix_message_inbox", Message.org_id, Message.risk, Message.due_at)
Index("uq_meta_active_identity", Account.channel, Account.external_id, unique=True,
      postgresql_where=Account.channel.in_(["whatsapp", "facebook"]) & Account.enabled.is_(True) & Account.identity_verified.is_(True),
      sqlite_where=Account.channel.in_(["whatsapp", "facebook"]) & Account.enabled.is_(True) & Account.identity_verified.is_(True))
