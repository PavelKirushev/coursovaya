"""Контекстные переменные и члены шаблона."""

from flask import g

from models import MediaObject, User, AuditLog, utcnow
from norel import table


def register_context(app):
    @app.before_request
    def load_user():
        from flask import session
        g.user = None
        uid = session.get("user_id")
        if uid:
            g.user = User.query.get(uid)

    @app.context_processor
    def inject_globals():
        return {"current_user": g.get("user"), "ROLES": ("owner", "steward", "admin", "auditor")}


ROLE_LABELS = {
    "owner": "Владелец данных",
    "steward": "Дата-стюард",
    "admin": "Администратор хранилища",
    "auditor": "Аудитор",
}


def require_role(*roles):
    from functools import wraps
    from flask import flash, redirect, url_for

    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            from flask import g
            if not g.get("user"):
                return redirect(url_for("auth.login"))
            if g.user.role not in roles:
                flash("У вас недостаточно прав для этого действия.", "warning")
                return redirect(url_for("main.dashboard"))
            return fn(*a, **kw)
        return wrapper
    return deco


def has_role(*roles):
    from flask import g
    u = g.get("user")
    return bool(u and u.role in roles)


def audit(action, entity=None, entity_id=None, detail=None, username=None):
    from flask import g
    u = g.get("user")
    uname = username or (u.username if u else "system")
    uid = u.id if u else None
    row = AuditLog(user_id=uid, username=uname, action=action, entity=entity,
                   entity_id=entity_id, detail=detail, created_at=utcnow())
    from extensions import db
    db.session.add(row)
    db.session.commit()