"""Модели базы данных (реляционное хранилище SQLite через SQLAlchemy)."""

from datetime import datetime, timezone

from extensions import db

ROLES = ("owner", "steward", "admin", "auditor")

STATUS_ACTIVE = "active"
STATUS_ARCHIVED = "archived"
STATUS_PENDING_DELETE = "pending_delete"
STATUS_DELETED = "deleted"

FILE_CATEGORIES = ("video", "audio", "image", "text", "document")


def utcnow():
    return datetime.utcnow()


class User(db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    full_name = db.Column(db.String(128), nullable=False)
    email = db.Column(db.String(128), nullable=True)
    group_note = db.Column(db.String(64), nullable=True)
    role = db.Column(db.String(16), nullable=False, default="owner")
    created_at = db.Column(db.DateTime, default=utcnow)

    objects = db.relationship("MediaObject", backref="owner", lazy="dynamic",
                              foreign_keys="MediaObject.owner_id")


class MediaObject(db.Model):
    __tablename__ = "media_objects"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(255), nullable=False)
    category = db.Column(db.String(16), nullable=False, index=True)
    file_type = db.Column(db.String(16), nullable=True)
    codec = db.Column(db.String(32), nullable=True)
    size_bytes = db.Column(db.BigInteger, nullable=False, default=0)
    path = db.Column(db.String(512), nullable=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_date = db.Column(db.DateTime, default=utcnow)
    modified_date = db.Column(db.DateTime, default=utcnow)
    accessed_date = db.Column(db.DateTime, default=utcnow)
    checksum = db.Column(db.String(64), nullable=True, index=True)
    status = db.Column(db.String(24), nullable=False, default=STATUS_ACTIVE)
    description = db.Column(db.Text, nullable=True)
    retention_days = db.Column(db.Integer, nullable=True)


class AuditLog(db.Model):
    __tablename__ = "audit_logs"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    username = db.Column(db.String(64), nullable=True)
    action = db.Column(db.String(128), nullable=False)
    entity = db.Column(db.String(64), nullable=True)
    entity_id = db.Column(db.Integer, nullable=True)
    detail = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, index=True)


class Backup(db.Model):
    __tablename__ = "backups"
    id = db.Column(db.Integer, primary_key=True)
    backup_type = db.Column(db.String(16), nullable=False)  # full / incremental
    path = db.Column(db.String(512), nullable=False)
    checksum = db.Column(db.String(64), nullable=True)
    size_bytes = db.Column(db.BigInteger, nullable=False, default=0)
    status = db.Column(db.String(24), nullable=False, default="ok")
    created_at = db.Column(db.DateTime, default=utcnow)


class RetentionRule(db.Model):
    __tablename__ = "retention_rules"
    id = db.Column(db.Integer, primary_key=True)
    category = db.Column(db.String(16), nullable=False, unique=True)
    retention_days = db.Column(db.Integer, nullable=False, default=730)
    action = db.Column(db.String(16), nullable=False, default="archive")  # archive/delete
    active = db.Column(db.Boolean, nullable=False, default=True)


def init_models():
    return True