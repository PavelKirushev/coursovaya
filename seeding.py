"""Начальное наполнение БД (пользователи и тестовый медиаархив)."""

from werkzeug.security import generate_password_hash

from extensions import db
from models import User, MediaObject, RetentionRule
from config import Config


def seed_if_empty():
    if User.query.count() == 0:
        users = [
            User(username="admin", password_hash=generate_password_hash("admin123"),
                 full_name="Администратор хранилища", role="admin", email="admin@trk.local"),
            User(username="steward", password_hash=generate_password_hash("steward123"),
                 full_name="Специалист по управлению данными", role="steward", email="steward@trk.local"),
            User(username="owner", password_hash=generate_password_hash("owner123"),
                 full_name="Владелец данных", role="owner", email="owner@trk.local"),
            User(username="auditor", password_hash=generate_password_hash("auditor123"),
                 full_name="Аудитор", role="auditor", email="auditor@trk.local"),
        ]
        db.session.add_all(users)
        db.session.commit()

    if RetentionRule.query.count() == 0:
        default_rules = [
            RetentionRule(category="video", retention_days=1095, action="archive", active=True),
            RetentionRule(category="audio", retention_days=730, action="archive", active=True),
            RetentionRule(category="image", retention_days=365, action="archive", active=True),
            RetentionRule(category="text", retention_days=365, action="archive", active=True),
            RetentionRule(category="document", retention_days=1825, action="archive", active=True),
        ]
        db.session.add_all(default_rules)
        db.session.commit()

    if MediaObject.query.count() == 0:
        try:
            from data_source import generate_media_archive
            from config import Config
            n = generate_media_archive(Config.MEDIA_ARCHIVE_DIR, n_files=60, seed=7)
            print(f"[seed] Сгенерировано медиафайлов: {n}")
        except Exception as e:
            print(f"[seed] Не удалось сгенерировать архив: {e}")