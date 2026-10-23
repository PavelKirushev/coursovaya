"""Подключение источника данных и сбор метаданных (п. 1.3).

Поддерживается подключение к каталогу файловой системы: сканирование,
вычисление контрольных сумм (SHA-256), сбор объёма, дат, типа, владельца.
Также предоставляется генератор тестового медиакаталога для имитации
медиаархива телерадиокомпании.
"""

import hashlib
import os
import random
import shutil
from datetime import datetime, timedelta, timezone

from models import MediaObject, AuditLog, utcnow
from extensions import db

CATEGORY_EXTS = {
    "video": (".mp4", ".mov", ".avi", ".mkv", ".mxf", ".ts"),
    "audio": (".wav", ".mp3", ".aac", ".flac", ".wma"),
    "image": (".jpg", ".jpeg", ".png", ".tiff", ".bmp"),
    "text": (".txt", ".json", ".xml", ".csv"),
    "document": (".doc", ".docx", ".pdf", ".ppt"),
}


def guess_category(name):
    ext = os.path.splitext(name)[1].lower()
    for cat, exts in CATEGORY_EXTS.items():
        if ext in exts:
            return cat
    return "document"


def sha256_of_file(path, limit=None):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
            if limit and f.tell() >= limit:
                break
    return h.hexdigest()


def scan_directory(path, current_user):
    """Сканирует каталог и добавляет файлы как объекты медиаархива."""
    if not os.path.isdir(path):
        raise FileNotFoundError(f"Каталог '{path}' не найден или недоступен.")
    added = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            full = os.path.join(root, name)
            try:
                st = os.stat(full)
            except OSError:
                continue
            checksum = sha256_of_file(full, limit=64 * 1024 * 1024)
            exists = MediaObject.query.filter_by(path=full).first()
            if exists:
                continue
            obj = MediaObject(
                name=name,
                category=guess_category(name),
                file_type=os.path.splitext(name)[1].lstrip(".").lower() or "bin",
                size_bytes=st.st_size,
                path=full,
                owner_id=current_user.id if current_user else None,
                created_date=datetime.fromtimestamp(st.st_ctime),
                modified_date=datetime.fromtimestamp(st.st_mtime),
                accessed_date=datetime.fromtimestamp(st.st_atime),
                checksum=checksum,
                status="active",
            )
            db.session.add(obj)
            added += 1
    db.session.commit()
    if current_user:
        db.session.add(AuditLog(user_id=current_user.id, username=current_user.username,
                                action="scan_directory", entity="MediaObject",
                                detail=f"Добавлено файлов: {added} из {path}", created_at=utcnow()))
        db.session.commit()
    return added


def generate_media_archive(target_dir, n_files=60, seed=7):
    """Генерирует имитацию медиакаталога ТРК с реалистичным содержимым.

    Для разных категорий используются разные шаблоны данных так, чтобы они
    по-разному сжимались (в тексте — паттерны, в «видео» — шум с паттернами и т.п.).
    """
    os.makedirs(target_dir, exist_ok=True)
    rng = random.Random(seed)
    now = datetime.now()
    created = []
    for i in range(n_files):
        cat = rng.choice(list(CATEGORY_EXTS.keys()))
        ext = rng.choice(CATEGORY_EXTS[cat])
        name = f"{cat[:4]}_{datetime.now().strftime('%Y%m%d')}_{i:03d}{ext}"
        path = os.path.join(target_dir, name)
        size = rng.choice([64, 128, 256, 512, 1024, 2048, 4096]) * 1024
        data = _make_content(cat, size, rng)
        with open(path, "wb") as f:
            f.write(data)
        # разброс дат
        days_ago = rng.randint(0, 2000)
        cdate = now - timedelta(days=days_ago)
        os.utime(path,
                 (cdate.timestamp(), cdate.timestamp()))
        created.append(path)
    return len(created)


def _make_content(cat, size, rng):
    """Создаёт псевдоконтент, ведёт себя аналогично реальным типам по сжимаемости."""
    if cat == "text":
        base = (b"reporter: breaking news 2026 episode telecast "
                b"studio camera audio control ".decode())
        pat = base.encode() * 4
        return (pat * (size // len(pat) + 1))[:size]
    if cat == "image":
        pat = bytes(rng.randint(0, 255) for _ in range(64))
        return (pat * (size // 64 + 1))[:size]  # RLE-сжимаемое изображение
    if cat == "audio":
        base = bytes(rng.randint(100, 110) for _ in range(128))
        return (base * (size // 128 + 1))[:size]
    # video / document — малое сжатие (псевдослучайный поток)
    return bytes(rng.randint(0, 255) for _ in range(size))


def reset_archive(config, target_count=60):
    """Полная перегенерация архива и очистка связанных объектов."""
    shutil.rmtree(config["MEDIA_ARCHIVE_DIR"], ignore_errors=True)
    n = generate_media_archive(config["MEDIA_ARCHIVE_DIR"], n_files=target_count)
    MediaObject.query.filter(MediaObject.path.like(config["MEDIA_ARCHIVE_DIR"] + "%")).delete()
    db.session.commit()
    return n