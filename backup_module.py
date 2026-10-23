"""Многоуровневое резервное копирование и восстановление (п. 1.11).

- Полное резервное копирование: копирование всех активных файлов архива.
- Инкрементальное: копирование изменённых/новых после последней полной/инкремент.
- Проверка целостности по контрольным суммам (SHA-256).
- Восстановление из копии с проверкой.
"""

import hashlib
import os
import shutil
from datetime import datetime
from models import MediaObject, Backup, AuditLog, utcnow
from extensions import db


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _manifest_dir(app):
    return os.path.join(app.config["BACKUP_DIR"])


def make_full_backup(app, current_user):
    src = app.config["MEDIA_ARCHIVE_DIR"]
    if not os.path.isdir(src):
        raise FileNotFoundError("Каталог медиаархива недоступен.")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = os.path.join(_manifest_dir(app), f"full_{stamp}")
    shutil.copytree(src, dest)
    checksum = _sha256_file_of_dir(dest)
    size = _dir_size(dest)
    b = Backup(backup_type="full", path=dest, checksum=checksum,
               size_bytes=size, status="ok", created_at=utcnow())
    db.session.add(b)
    db.session.commit()
    _log(current_user, "backup_full", "Backup", b.id, dest)
    return b


def make_incremental_backup(app, current_user):
    src = app.config["MEDIA_ARCHIVE_DIR"]
    if not os.path.isdir(src):
        raise FileNotFoundError("Каталог медиаархива недоступен.")
    last_full = Backup.query.filter_by(backup_type="full", status="ok").order_by(
        Backup.created_at.desc()).first()
    last_any = Backup.query.filter_by(status="ok").order_by(
        Backup.created_at.desc()).first()
    ref = last_full or last_any
    ref_time = ref.created_at if ref else datetime.fromtimestamp(0)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = os.path.join(_manifest_dir(app), f"incr_{stamp}")
    os.makedirs(dest, exist_ok=True)
    copied = 0
    for name in os.listdir(src):
        full = os.path.join(src, name)
        if os.path.isfile(full):
            mtime = os.path.getmtime(full)
            mdt = datetime.fromtimestamp(mtime)
            if mdt > ref_time:
                shutil.copy2(full, dest)
                copied += 1
    checksum = _sha256_file_of_dir(dest)
    size = _dir_size(dest)
    b = Backup(backup_type="incremental", path=dest, checksum=checksum,
               size_bytes=size, status="ok", created_at=utcnow())
    db.session.add(b)
    db.session.commit()
    _log(current_user, "backup_incremental", "Backup", b.id, f"{dest} ({copied} файлов)")
    return b


def verify_backup(bid):
    b = Backup.query.get(bid)
    if not b:
        raise ValueError("Копия не найдена.")
    ok = os.path.isdir(b.path)
    integrity_ok = False
    if ok:
        checksum = _sha256_file_of_dir(b.path)
        integrity_ok = (checksum == b.checksum)
    return {"backup": b, "exists": ok, "integrity_ok": integrity_ok,
            "checksum_now": checksum if ok else None}


def restore_backup(bid, app, current_user):
    b = Backup.query.get(bid)
    if not b:
        raise ValueError("Копия не найдена.")
    if not os.path.isdir(b.path):
        raise FileNotFoundError("Файлы копии недоступны на диске.")
    checksum = _sha256_file_of_dir(b.path)
    if checksum != b.checksum:
        raise ValueError("Нарушена целостность копии: контрольная сумма не совпадает.")
    dest_dir = app.config["MEDIA_ARCHIVE_DIR"]
    counter = 0
    for name in os.listdir(b.path):
        src_file = os.path.join(b.path, name)
        if os.path.isfile(src_file):
            shutil.copy2(src_file, os.path.join(dest_dir, name))
            counter += 1
    _log(current_user, "restore", "Backup", b.id, f"Восстановлено файлов: {counter}")
    return counter


def _dir_size(path):
    total = 0
    for root, _d, files in os.walk(path):
        for f in files:
            total += os.path.getsize(os.path.join(root, f))
    return total


def _sha256_file_of_dir(path):
    h = hashlib.sha256()
    for root, _d, files in sorted(os.walk(path)):
        for f in sorted(files):
            p = os.path.join(root, f)
            h.update(f.encode())
            with open(p, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
    return h.hexdigest()


def _log(user, action, entity, eid, detail):
    db.session.add(AuditLog(user_id=user.id if user else None,
                            username=user.username if user else "system",
                            action=action, entity=entity, entity_id=eid,
                            detail=detail, created_at=utcnow()))
    db.session.commit()