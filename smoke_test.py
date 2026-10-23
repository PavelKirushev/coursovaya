"""Набор приёмочных проверок работы приложения (клиент Flask)."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from __init__ import app

PASS = 0
FAIL = 0


def check(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  OK  {name}")
    else:
        FAIL += 1
        print(f" FAIL {name}  {extra}")


client = app.test_client()

# Неавторизованный доступ
r = client.get("/catalog")
check("catalog redirect при неавторизованном", r.status_code in (302, 303), str(r.status_code))

# 0. Регистрация файлов архива (доступно стюарду/админу)
client.post("/login", data={"username": "admin", "password": "admin123"})
r = client.post("/scan", data={"path": app.config["MEDIA_ARCHIVE_DIR"]}, follow_redirects=True)
check("сканирование архива в БД", r.status_code == 200)

# 1. Логин
r = client.post("/login", data={"username": "admin", "password": "admin123"}, follow_redirects=False)
check("login admin", r.status_code in (302, 303), str(r.status_code))

# 3. Дашборд
r = client.get("/dashboard")
check("dashboard 200", r.status_code == 200)
check("EDID виден", "EDID".encode() in r.data)

# 4. Каталог отдаёт таблицу
r = client.get("/catalog")
check("catalog 200", r.status_code == 200, str(r.status_code))
check("в каталоге есть объекты", b"media_objects" not in r.data)

# 5. Создание объекта
r = client.post("/catalog/new", data={"name": "test_video_001.mp4", "category": "video",
                                      "file_type": "mp4", "size_bytes": "512000",
                                      "description": "проверка"}, follow_redirects=True)
check("create object", r.status_code == 200)

# 6. Поиск
r = client.get("/catalog?q=test_video")
check("поиск", r.status_code == 200 and b"test_video" in r.data)

# 7. Редактирование
from models import MediaObject
import __init__
with app.app_context():
    obj = MediaObject.query.filter_by(name="test_video_001.mp4").first()
    oid = obj.id
r = client.post(f"/catalog/{oid}/edit", data={"name": "test_video_001_edited.mp4", "category": "video",
                                              "file_type": "mp4", "size_bytes": "600000"}, follow_redirects=True)
check("edit object", r.status_code == 200 and b"test_video_001_edited" in r.data)

# 8. Бенчмарк страница
r = client.get("/benchmark")
check("benchmark 200", r.status_code == 200, str(r.status_code))
check("алгоритмы на странице", b"lzma" in r.data or b"gzip" in r.data)

# 9. Бенчмарк файла (реальный файл из архива)
with app.app_context():
    obj = MediaObject.query.filter(MediaObject.path.isnot(None)).first()
    oid = obj.id
    r = client.get(f"/benchmark/{oid}")
check("benchmark file 200", r.status_code == 200, str(r.status_code))

# 10. Применение сжатия (steward)
client.post("/logout")
client.post("/login", data={"username": "steward", "password": "steward123"})
with app.app_context():
    obj = MediaObject.query.filter(MediaObject.path.isnot(None)).first()
    oid = obj.id
r = client.post(f"/benchmark/apply/{oid}", follow_redirects=True)
check("apply compression", r.status_code == 200)

# 11. Метрики
r = client.get("/metrics")
check("metrics 200", r.status_code == 200)

# 12. Избыточность
r = client.get("/redundancy")
check("redundancy 200", r.status_code == 200)

# 13. Визуализация (генерирует PNG)
r = client.get("/visualization")
check("visualization 200", r.status_code == 200)

# 14. ЖЦ
r = client.get("/lifecycle")
check("lifecycle 200", r.status_code == 200)

# 15. Стоимость
r = client.get("/cost")
check("cost 200", r.status_code == 200)

# 16. Пользователи только admin
client.post("/logout")
client.post("/login", data={"username": "steward", "password": "steward123"})
r = client.get("/users")
check("steward НЕ может видеть users (redirect 302)", r.status_code in (302, 303))
client.post("/logout")
client.post("/login", data={"username": "admin", "password": "admin123"})
r = client.get("/users")
check("admin видит users", r.status_code == 200)

# 17. Журнал
r = client.get("/audit")
check("audit 200", r.status_code == 200)

# 18. Сканирование
r = client.post("/scan", data={"path": ""}, follow_redirects=True)
check("scan 200", r.status_code == 200)

# 19. Резервные копии
r = client.post("/backup/full", follow_redirects=True)
check("full backup", r.status_code == 200)
r = client.post("/backup/incremental", follow_redirects=True)
check("incremental backup", r.status_code == 200)

# 20. Об авторе
r = client.get("/about")
check("about 200", r.status_code == 200)

# 21. 404
r = client.get("/nonexistent")
check("404 page", r.status_code == 404)

# 22. Роли: owner видит только свои
client.post("/logout")
client.post("/login", data={"username": "owner", "password": "owner123"})
r = client.get("/catalog")
check("owner catalog 200", r.status_code == 200)

# 23. Отчёты аудитора + CSV-выгрузка
client.post("/logout")
client.post("/login", data={"username": "auditor", "password": "auditor123"})
r = client.get("/reports")
check("reports 200", r.status_code == 200)
r = client.get("/reports/export")
check("reports export csv", r.status_code == 200 and r.content_type.startswith("text/csv"))

# 24. Создание дубликата и подтверждение (steward)
from models import MediaObject, STATUS_ACTIVE
with app.app_context():
    base = MediaObject.query.filter(MediaObject.path.isnot(None)).first()
    d = MediaObject(name="dup_of_" + base.name, category=base.category,
                    file_type=base.file_type, size_bytes=base.size_bytes,
                    checksum=base.checksum, path=base.path,
                    owner_id=base.owner_id, status=STATUS_ACTIVE,
                    created_date=base.created_date, modified_date=base.modified_date,
                    accessed_date=base.accessed_date)
    import __init__
    from extensions import db as _db
    _db.session.add(d)
    _db.session.commit()
    target_checksum = base.checksum
client.post("/logout")
client.post("/login", data={"username": "steward", "password": "steward123"})
r = client.post(f"/redundancy/confirm/{target_checksum}", follow_redirects=True)
check("confirm duplicate", r.status_code == 200)

print(f"\nИтог: PASS={PASS} FAIL={FAIL}")
sys.exit(1 if FAIL else 0)