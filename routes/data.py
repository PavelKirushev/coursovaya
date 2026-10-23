"""Маршруты каталога данных: таблица, CRUD, поиск, сортировка, избыточность, ЖЦ."""

from datetime import datetime, timedelta, timezone

from flask import Blueprint, render_template, request, redirect, url_for, flash, g
from sqlalchemy import or_

from extensions import db
from models import (MediaObject, AuditLog, RetentionRule, utcnow,
                    STATUS_ACTIVE, STATUS_ARCHIVED, STATUS_PENDING_DELETE,
                    STATUS_DELETED, FILE_CATEGORIES)
from context import require_role, has_role, audit
from metrics import human_size, duplicates_info, dark_data

bp = Blueprint("data", __name__)

FIELDS = {
    "video": ["name", "category", "file_type", "codec", "size_bytes", "owner_id",
              "created_date", "modified_date", "accessed_date", "checksum", "status"],
}


@bp.route("/catalog")
@require_role("owner", "steward", "admin", "auditor")
def catalog():
    q = MediaObject.query
    # Фильтр: в зависимости от роли
    search = (request.args.get("q") or "").strip()
    category = request.args.get("category") or ""
    sort = request.args.get("sort") or "name"
    order = request.args.get("order") or "asc"
    status = request.args.get("status") or ""

    if g.user.role == "owner":
        q = q.filter(MediaObject.owner_id == g.user.id)

    if category:
        q = q.filter(MediaObject.category == category)
    if status:
        if status == "deleted":
            q = q.filter(MediaObject.status == STATUS_DELETED)
        elif status == "archived":
            q = q.filter(MediaObject.status == STATUS_ARCHIVED)
        elif status == "pending_delete":
            q = q.filter(MediaObject.status == STATUS_PENDING_DELETE)
        else:
            q = q.filter(MediaObject.status == STATUS_ACTIVE)
    else:
        q = q.filter(MediaObject.status != STATUS_DELETED)

    if search:
        like = f"%{search}%"
        q = q.filter(or_(MediaObject.name.ilike(like),
                         MediaObject.file_type.ilike(like),
                         MediaObject.codec.ilike(like),
                         MediaObject.checksum.ilike(like)))

    sortable = {
        "name": MediaObject.name, "size": MediaObject.size_bytes,
        "created": MediaObject.created_date, "accessed": MediaObject.accessed_date,
        "category": MediaObject.category, "status": MediaObject.status,
        "type": MediaObject.file_type,
    }
    col = sortable.get(sort, MediaObject.name)
    if order == "desc":
        q = q.order_by(col.desc())
    else:
        q = q.order_by(col.asc())

    objects = q.all()
    return render_template("catalog.html", objects=objects, human_size=human_size,
                           category=category, search=search, sort=sort, order=order,
                           status=status, categories=FILE_CATEGORIES)


@bp.route("/catalog/new", methods=["GET", "POST"])
@require_role("owner", "steward", "admin")
def create_object():
    if request.method == "POST":
        try:
            size = int(request.form.get("size_bytes") or 0)
            if size < 0:
                raise ValueError("Объём не может быть отрицательным.")
            obj = MediaObject(
                name=(request.form.get("name") or "").strip(),
                category=request.form.get("category") or "document",
                file_type=(request.form.get("file_type") or "").strip(),
                codec=(request.form.get("codec") or "").strip() or None,
                size_bytes=size,
                description=(request.form.get("description") or "").strip() or None,
                owner_id=g.user.id if g.user.role == "owner" else None,
                created_date=utcnow(), modified_date=utcnow(), accessed_date=utcnow(),
                status=STATUS_ACTIVE,
            )
            if g.user.role != "owner":
                obj.owner_id = (request.form.get("owner_id") or "").strip() or None
            if not obj.name:
                flash("Наименование обязательно.", "danger")
                return redirect(url_for("data.create_object"))
            db.session.add(obj)
            db.session.commit()
            audit("create", "MediaObject", obj.id, f"Создан объект {obj.name}")
            flash("Объект создан.", "success")
            return redirect(url_for("data.catalog"))
        except ValueError as e:
            flash(f"Некорректный ввод: {e}", "danger")
            return redirect(url_for("data.create_object"))
    users = _all_users() if has_role("admin", "steward") else []
    return render_template("object_form.html", obj=None, categories=FILE_CATEGORIES,
                           users=users, is_new=True)


@bp.route("/catalog/<int:oid>/edit", methods=["GET", "POST"])
@require_role("owner", "steward", "admin")
def edit_object(oid):
    obj = MediaObject.query.get_or_404(oid)
    if g.user.role == "owner" and obj.owner_id != g.user.id:
        flash("Вы можете редактировать только свои объекты.", "warning")
        return redirect(url_for("data.catalog"))
    if request.method == "POST":
        try:
            size = int(request.form.get("size_bytes") or 0)
            if size < 0:
                raise ValueError("Объём не может быть отрицательным.")
            old_name = obj.name
            obj.name = (request.form.get("name") or "").strip()
            obj.category = request.form.get("category") or obj.category
            obj.file_type = (request.form.get("file_type") or "").strip()
            obj.codec = (request.form.get("codec") or "").strip() or None
            obj.size_bytes = size
            obj.description = (request.form.get("description") or "").strip() or None
            obj.modified_date = utcnow()
            db.session.commit()
            audit("update", "MediaObject", obj.id,
                  detail=f"Изменён объект {old_name} -> {obj.name}, size={size}")
            flash("Объект обновлён.", "success")
            return redirect(url_for("data.catalog"))
        except ValueError as e:
            flash(f"Некорректный ввод: {e}", "danger")
    users = _all_users() if has_role("admin", "steward") else []
    return render_template("object_form.html", obj=obj, categories=FILE_CATEGORIES,
                           users=users, is_new=False)


@bp.route("/catalog/<int:oid>/delete", methods=["POST"])
@require_role("owner", "steward", "admin")
def delete_object(oid):
    obj = MediaObject.query.get_or_404(oid)
    if g.user.role == "owner" and obj.owner_id != g.user.id:
        flash("Вы можете удалять только свои объекты.", "warning")
        return redirect(url_for("data.catalog"))
    name = obj.name
    db.session.delete(obj)
    db.session.commit()
    audit("delete", "MediaObject", oid, f"Удалён объект {name}")
    flash("Объект удалён.", "success")
    return redirect(url_for("data.catalog"))


@bp.route("/catalog/<int:oid>/archive", methods=["POST"])
@require_role("steward", "admin")
def archive_object(oid):
    obj = MediaObject.query.get_or_404(oid)
    obj.status = STATUS_ARCHIVED
    obj.modified_date = utcnow()
    db.session.commit()
    audit("archive", "MediaObject", oid, f"Архивирован объект {obj.name}")
    flash("Объект переведён в архив.", "success")
    return redirect(url_for("data.catalog"))


@bp.route("/catalog/<int:oid>/request_delete", methods=["POST"])
@require_role("owner", "steward", "admin")
def request_delete(oid):
    obj = MediaObject.query.get_or_404(oid)
    if g.user.role == "owner" and obj.owner_id != g.user.id:
        flash("Нельзя запросить удаление чужого объекта.", "warning")
        return redirect(url_for("data.catalog"))
    obj.status = STATUS_PENDING_DELETE
    db.session.commit()
    audit("request_delete", "MediaObject", oid,
          f"Запрошено удаление объекта {obj.name} (ожидает подтверждения)")
    flash("Запрошено удаление. Требуется подтверждение администратора.", "info")
    return redirect(url_for("data.catalog"))


@bp.route("/catalog/<int:oid>/confirm_delete", methods=["POST"])
@require_role("admin")
def confirm_delete(oid):
    obj = MediaObject.query.get_or_404(oid)
    if obj.status != STATUS_PENDING_DELETE:
        flash("Удаление не запрашивалось.", "warning")
        return redirect(url_for("data.catalog"))
    obj.status = STATUS_DELETED
    obj.accessed_date = utcnow()
    db.session.commit()
    audit("confirm_delete", "MediaObject", oid, f"Подтверждено и выполнено удаление {obj.name}")
    flash("Объект удалён безопасно (логическое удаление).", "success")
    return redirect(url_for("data.catalog"))


@bp.route("/redundancy")
@require_role("steward", "admin", "auditor", "owner")
def redundancy():
    dup_groups, wasted = duplicates_info()
    dark_rows, dark_vol = dark_data(365)
    return render_template("redundancy.html", dup_groups=dup_groups,
                           wasted=wasted, wasted_human=human_size(wasted),
                           dark_rows=dark_rows, dark_vol=dark_vol,
                           dark_vol_human=human_size(dark_vol), human_size=human_size)


@bp.route("/redundancy/confirm/<checksum>", methods=["POST"])
@require_role("steward", "admin")
def confirm_duplicate(checksum):
    items = MediaObject.query.filter_by(checksum=checksum,
                                        status=STATUS_ACTIVE).all()
    if len(items) < 2:
        flash("Группа дубликатов не найдена.", "warning")
        return redirect(url_for("data.redundancy"))
    keeper = items[0]
    archived = 0
    for it in items[1:]:
        it.status = STATUS_ARCHIVED
        it.modified_date = utcnow()
        archived += 1
    db.session.commit()
    audit("confirm_duplicate", "MediaObject", keeper.id,
          f"Подтверждены дубликаты (SHA-256 {checksum[:16]}…): {archived} копий в архив, "
          f"эталон — {keeper.name}")
    flash(f"Подтверждено: {archived} дубликатов переведены в архив. Эталон: {keeper.name}.",
          "success")
    return redirect(url_for("data.redundancy"))


@bp.route("/lifecycle")
@require_role("steward", "admin")
def lifecycle():
    rules = RetentionRule.query.all()
    return render_template("lifecycle.html", rules=rules, human_size=human_size)


@bp.route("/lifecycle/rules/<int:rid>", methods=["POST"])
@require_role("steward", "admin")
def update_rule(rid):
    rule = RetentionRule.query.get_or_404(rid)
    try:
        rule.retention_days = int(request.form.get("retention_days") or 0)
        if rule.retention_days <= 0:
            raise ValueError("Срок хранения должен быть положительным.")
    except ValueError as e:
        flash(f"Некорректный срок хранения: {e}", "danger")
        return redirect(url_for("data.lifecycle"))
    rule.action = request.form.get("action") or "archive"
    rule.active = bool(request.form.get("active"))
    db.session.commit()
    audit("update_rule", "RetentionRule", rule.id,
          f"Обновлено правило хранения {rule.category}")
    flash("Правило обновлено.", "success")
    return redirect(url_for("data.lifecycle"))


@bp.route("/lifecycle/apply", methods=["POST"])
@require_role("steward", "admin")
def apply_lifecycle():
    """Применяет правила хранения: архив/удаление по истечении срока."""
    now = utcnow()
    processed = 0
    rules = {r.category: r for r in RetentionRule.query.all()}
    for obj in MediaObject.query.filter(MediaObject.status == STATUS_ACTIVE).all():
        rule = rules.get(obj.category)
        retention = rule.retention_days if rule else (obj.retention_days or 730)
        age = (now - (obj.created_date or now)).days
        if age > retention:
            if rule and rule.action == "delete":
                obj.status = STATUS_PENDING_DELETE
                audit("lifecycle_delete", "MediaObject", obj.id,
                      f"Срок хранения истёк ({age}д > {retention}д), требуется удаление")
            else:
                obj.status = STATUS_ARCHIVED
                audit("lifecycle_archive", "MediaObject", obj.id,
                      f"Срок хранения истёк ({age}д > {retention}д), отправлен в архив")
            processed += 1
    db.session.commit()
    flash(f"Правила применены: обработано объектов — {processed}.", "success")
    return redirect(url_for("data.lifecycle"))


def _all_users():
    from models import User
    return User.query.all()