"""Аутентификация и авторизация (п. 1.2, 1.12).

Пароли хранятся только в виде криптографического хеша с солью
(werkzeug.generate_password_hash / pbkdf2:sha256), открыто не хранятся.
"""

from flask import Blueprint, render_template, request, redirect, url_for, flash, session, g
from werkzeug.security import generate_password_hash, check_password_hash

from extensions import db
from models import User, AuditLog, utcnow
from context import audit

bp = Blueprint("auth", __name__)

VALID_ROLES = ("owner", "steward", "admin", "auditor")


def init_auth(app):
    @app.before_request
    def load_user():
        g.user = None
        uid = session.get("user_id")
        if uid:
            g.user = db.session.get(User, uid)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        user = User.query.filter_by(username=username).first()
        if user and check_password_hash(user.password_hash, password):
            session.clear()
            session["user_id"] = user.id
            audit("login", "User", user.id, f"Вход в систему")
            return redirect(url_for("main.dashboard"))
        flash("Неверное имя пользователя или пароль.", "danger")
        return redirect(url_for("auth.login"))
    return render_template("auth/login.html")


@bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        confirm = request.form.get("confirm") or ""
        full_name = (request.form.get("full_name") or "").strip()
        email = (request.form.get("email") or "").strip()
        role = request.form.get("role", "owner")
        if role not in VALID_ROLES:
            role = "owner"
        if not username or not password or not full_name:
            flash("Заполните все обязательные поля.", "danger")
            return redirect(url_for("auth.register"))
        if password != confirm:
            flash("Пароли не совпадают.", "danger")
            return redirect(url_for("auth.register"))
        if User.query.filter_by(username=username).first():
            flash("Пользователь с таким именем уже существует.", "danger")
            return redirect(url_for("auth.register"))
        user = User(username=username,
                    password_hash=generate_password_hash(password),
                    full_name=full_name, email=email, role=role)
        db.session.add(user)
        db.session.commit()
        audit("register", "User", user.id, f"Регистрация пользователя {username}", username)
        session["user_id"] = user.id
        flash("Регистрация успешна.", "success")
        return redirect(url_for("main.dashboard"))
    return render_template("auth/register.html")


@bp.route("/logout")
def logout():
    if g.get("user"):
        audit("logout", "User", g.user.id, "Выход из системы")
    session.clear()
    flash("Вы вышли из системы.", "info")
    return redirect(url_for("auth.login"))