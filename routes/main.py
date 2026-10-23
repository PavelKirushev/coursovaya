"""Маршруты: главная страница, дашборд, об авторе."""

from datetime import datetime

from flask import Blueprint, render_template, g

from context import require_role, has_role, audit
from metrics import aggregate_metrics, human_size, recommendations, history, save_metrics_snapshot
from norel import table

bp = Blueprint("main", __name__)


@bp.route("/")
def index():
    if g.get("user"):
        return redirect_dashboard()
    from flask import redirect, url_for
    return redirect(url_for("auth.login"))


def redirect_dashboard():
    from flask import redirect, url_for
    return redirect(url_for("main.dashboard"))


@bp.route("/dashboard")
def dashboard():
    if not g.get("user"):
        from flask import redirect, url_for
        return redirect(url_for("auth.login"))
    metrics = aggregate_metrics(dark_days=365)
    recs = recommendations(metrics)
    from flask import current_app
    save_metrics_snapshot(current_app, metrics)
    return render_template("dashboard.html", metrics=metrics, recs=recs,
                           human_size=human_size)


@bp.route("/about")
def about():
    return render_template("about.html",
                           started="01.10.2025",
                           finished="01.06.2026")