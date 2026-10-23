import os

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY") or "media-eco-course-secret-key-2026"
    SQLALCHEMY_DATABASE_URI = "sqlite:///" + os.path.join(BASE_DIR, "data", "media.db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    MEDIA_ARCHIVE_DIR = os.path.join(BASE_DIR, "media_archive")
    BACKUP_DIR = os.path.join(BASE_DIR, "data", "backups")
    NOSQL_PATH = os.path.join(BASE_DIR, "data", "norel_tinydb.json")
    CHART_DIR = os.path.join(BASE_DIR, "static", "charts")


def ensure_dirs(cfg):
    db_path = cfg.get("SQLALCHEMY_DATABASE_URI", "").replace("sqlite:///", "")
    for d in [os.path.dirname(db_path),
              cfg.get("MEDIA_ARCHIVE_DIR"), cfg.get("BACKUP_DIR"),
              cfg.get("CHART_DIR"), os.path.dirname(cfg.get("NOSQL_PATH"))]:
        if d:
            os.makedirs(d, exist_ok=True)