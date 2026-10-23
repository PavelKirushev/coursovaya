"""Маршруты администратора: пользователи/роли, резервное копирование, стоимость."""

import os

from flask import (Blueprint, render_template, request, redirect, url_for,
                   flash, g, current_app)

from extensions import db
from models import User, Backup, AuditLog, utcnow
from context import require_role, audit
from metrics import aggregate_metrics, human_size
from cost_module import get_config, set_config, compute
from backup_module import (make_full_backup, make_incremental_backup,
                           verify_backup, restore_backup)
from data_source import scan_directory, reset_archive

bp = Blueprint("admin", __name__)


@bp.route("/users")
@require_role("admin")
def users_page():
    users = User.query.order_by(User.username).all()
    return render_template("users.html", users=users)


@bp.route("/users/<int:uid>/role", methods=["POST"])
@require_role("admin")
def change_role(uid):
    user = db.session.get(User, uid)
    if not user:
        flash("Пользователь не найден.", "danger")
        return redirect(url_for("admin.users_page"))
    new_role = request.form.get("role")
    if new_role not in ("owner", "steward", "admin", "auditor"):
        flash("Недопустимая роль.", "danger")
        return redirect(url_for("admin.users_page"))
    old_role = user.role
    user.role = new_role
    db.session.commit()
    db.session.add(AuditLog(user_id=g.user.id, username=g.user.username,
                            action="change_role", entity="User", entity_id=uid,
                            detail=f"Роль {old_role} -> {new_role}", created_at=utcnow()))
    db.session.commit()
    audit("change_role", "User", uid, f"Смена роли {user.username}: {old_role} -> {new_role}")
    flash("Роль обновлена.", "success")
    return redirect(url_for("admin.users_page"))


@bp.route("/users/<int:uid>/delete", methods=["POST"])
@require_role("admin")
def delete_user(uid):
    user = db.session.get(User, uid)
    if not user:
        flash("Пользователь не найден.", "danger")
        return redirect(url_for("admin.users_page"))
    if user.id == g.user.id:
        flash("Нельзя удалить собственную учётную запись.", "warning")
        return redirect(url_for("admin.users_page"))
    db.session.delete(user)
    db.session.commit()
    audit("delete_user", "User", uid, f"Удалён пользователь {user.username}")
    flash("Пользователь удалён.", "success")
    return redirect(url_for("admin.users_page"))


@bp.route("/backup")
@require_role("admin")
def backup_page():
    backups = Backup.query.order_by(Backup.created_at.desc()).all()
    return render_template("backup.html", backups=backups, human_size=human_size)


@bp.route("/backup/full", methods=["POST"])
@require_role("admin")
def backup_full():
    try:
        b = make_full_backup(current_app, g.user)
        flash(f"Полная резервная копия создана ({human_size(b.size_bytes)}).", "success")
    except Exception as e:
        flash(f"Ошибка резервного копирования: {e}", "danger")
    return redirect(url_for("admin.backup_page"))


@bp.route("/backup/incremental", methods=["POST"])
@require_role("admin")
def backup_incremental():
    try:
        b = make_incremental_backup(current_app, g.user)
        flash(f"Инкрементальная копия создана ({human_size(b.size_bytes)}).", "success")
    except Exception as e:
        flash(f"Ошибка резервного копирования: {e}", "danger")
    return redirect(url_for("admin.backup_page"))


@bp.route("/backup/<int:bid>/verify", methods=["POST"])
@require_role("admin")
def backup_verify(bid):
    try:
        r = verify_backup(bid)
        b = r["backup"]
        if r["exists"] and r["integrity_ok"]:
            flash(f"Копия {b.backup_type} #{b.id} проверена: целостность подтверждена.", "success")
        else:
            flash(f"Копия {b.backup_type} #{b.id}: целостность НАРУШЕНА или файлы отсутствуют.", "danger")
    except Exception as e:
        flash(f"Ошибка проверки: {e}", "danger")
    return redirect(url_for("admin.backup_page"))


@bp.route("/backup/<int:bid>/restore", methods=["POST"])
@require_role("admin")
def backup_restore(bid):
    try:
        n = restore_backup(bid, current_app, g.user)
        flash(f"Восстановлено файлов из копии #{bid}: {n}.", "success")
    except Exception as e:
        flash(f"Ошибка восстановления: {e}", "danger")
    return redirect(url_for("admin.backup_page"))


@bp.route("/cost", methods=["GET", "POST"])
@require_role("admin", "steward")
def cost_page():
    if request.method == "POST":
        try:
            cost = float(request.form.get("cost_per_gb"))
            energy = float(request.form.get("energy_per_gb"))
            if cost < 0 or energy < 0:
                raise ValueError("Значения не могут быть отрицательными")
            set_config(cost, energy)
            audit("update_cost", "cost", None, "Обновлены удельные показатели стоимости/энергии")
            flash("Удельные показатели обновлены.", "success")
        except ValueError as e:
            flash(f"Некорректное значение: {e}", "danger")
        return redirect(url_for("admin.cost_page"))
    metrics = aggregate_metrics(dark_days=365)
    cost = compute(metrics)
    return render_template("cost.html", cost=cost, human_size=human_size)


@bp.route("/scan", methods=["GET", "POST"])
@require_role("admin", "steward")
def scan_page():
    if request.method == "POST":
        path = (request.form.get("path") or "").strip()
        try:
            n = scan_directory(path or current_app.config["MEDIA_ARCHIVE_DIR"], g.user)
            flash(f"Сканирование завершено: добавлено объектов — {n}.", "success")
        except FileNotFoundError as e:
            flash(str(e), "danger")
        except Exception as e:
            flash(f"Ошибка сканирования: {e}", "danger")
        return redirect(url_for("admin.scan_page"))
    return render_template("scan.html", archive_dir=current_app.config["MEDIA_ARCHIVE_DIR"])


@bp.route("/scan/reset", methods=["POST"])
@require_role("admin")
def scan_reset():
    try:
        n = reset_archive(current_app.config, target_count=60)
        audit("reset_archive", "MediaObject", None, "Перегенерирован тестовый медиаархив")
        flash(f"Медиаархив пересоздан: файлов — {n}.", "success")
    except Exception as e:
        flash(f"Ошибка: {e}", "danger")
    return redirect(url_for("admin.scan_page"))


@bp.route("/audit")
@require_role("auditor", "admin")
def audit_page():
    logs = AuditLog.query.order_by(AuditLog.created_at.desc()).limit(300).all()
    return render_template("audit.html", logs=logs)


@bp.route("/reports")
@require_role("auditor", "admin")
def reports_page():
    from metrics import aggregate_metrics, recommendations, human_size
    metrics = aggregate_metrics(dark_days=365)
    recs = recommendations(metrics)
    return render_template("reports.html", metrics=metrics, recs=recs,
                           human_size=human_size)


@bp.route("/reports/export")
@require_role("auditor", "admin")
def reports_export():
    """Выгрузка отчёта об экологичности данных в CSV."""
    import csv
    import io
    from flask import Response
    from metrics import aggregate_metrics, history
    from norel import table

    metrics = aggregate_metrics(dark_days=365)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Показатель", "Значение"])
    w.writerow(["EDID (%)", metrics["edid"]])
    w.writerow(["Токсичность (%)", metrics["toxicity"]])
    w.writerow(["Общий объём (байт)", metrics["volume"]])
    w.writerow(["Групп дубликатов", metrics["duplicated_groups"]])
    w.writerow(["Избыточный объём (байт)", metrics["duplicated_wasted"]])
    w.writerow(["Тёмных объектов", metrics["dark_count"]])
    w.writerow(["Тёмный объём (байт)", metrics["dark_volume"]])
    w.writerow(["Средний возраст (дн)", metrics["age"]["avg"]])
    w.writerow(["Максимальный возраст (дн)", metrics["age"]["max"]])
    w.writerow(["Коэффициент сжимаемости", metrics["compressibility"]["ratio"]])
    for k, v in metrics["components"].items():
        w.writerow([f"Токсичность: {k} (%)", v])
    w.writerow([])
    w.writerow(["Время", "EDID (%)"])
    for h in sorted(history(), key=lambda d: d.get("timestamp", 0)):
        w.writerow([h.get("iso"), h.get("edid")])

    payload = "\ufeff" + buf.getvalue()
    return Response(payload, mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition":
                             "attachment; filename=ecology_report.csv"})