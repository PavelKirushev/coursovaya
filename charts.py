"""Генерация диаграмм (matplotlib) в файлы PNG (п. 1.13)."""

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from metrics import aggregate_metrics, history, human_size, count_by_category


def _save(fig, name, app):
    import os
    path = os.path.join(app.config["CHART_DIR"], name)
    fig.savefig(path, bbox_inches="tight", dpi=90)
    plt.close(fig)
    return name


def charts_for(app):
    m = aggregate_metrics(dark_days=365)
    out = {}
    out["categories"] = _category_chart(app)
    out["toxicity_components"] = _toxicity_components_chart(app, m)
    out["history"] = _history_chart(app)
    out["volume_dynamics"] = _volume_dynamics_chart(app)
    out["age"] = _age_chart(app, m)
    return out


def _category_chart(app):
    counts = count_by_category()
    labels = list(counts.keys())
    vals = list(counts.values())
    fig, ax = plt.subplots(figsize=(6, 3.5))
    ax.bar(labels, vals, color="#4a7baf")
    ax.set_title("Распределение объектов по категориям")
    ax.set_ylabel("Количество")
    for i, v in enumerate(vals):
        ax.text(i, v + 0.2, str(v), ha="center")
    return _save(fig, "categories.png", app)


def _toxicity_components_chart(app, m):
    comp = m["components"]
    labels = list(comp.keys())
    vals = [comp[k] for k in labels]
    fig, ax = plt.subplots(figsize=(6, 3.5))
    ax.bar(labels, vals, color="#b0684a")
    ax.set_title("Составляющие токсичности данных, %")
    ax.set_ylabel("Уровень токсичности, %")
    for i, v in enumerate(vals):
        ax.text(i, v + 0.5, f"{v:.1f}", ha="center")
    return _save(fig, "toxicity_components.png", app)


def _history_chart(app):
    hist = sorted(history(), key=lambda d: d.get("timestamp", 0))
    if len(hist) < 2:
        hist = [_demo_history(1)]
    ts = [d.get("iso", "") for d in hist]
    edid = [d.get("edid", 0) for d in hist]
    fig, ax = plt.subplots(figsize=(6, 3.5))
    ax.plot(range(len(edid)), edid, marker="o", color="#2f7d4f")
    ax.set_title("Динамика индекса экологичности данных (EDID)")
    ax.set_ylabel("EDID, %")
    ax.set_xticks(range(len(edid)))
    ax.set_xticklabels([t[5:16] for t in ts], rotation=20, fontsize=7)
    return _save(fig, "history.png", app)


def _demo_history(k):
    return {"timestamp": 0, "iso": "2026-01-01T00:00:00", "edid": 0}


def _volume_dynamics_chart(app):
    # имитация динамики роста объёма (по категориям из текущего среза)
    counts = count_by_category()
    totals = {k: 0 for k in counts}
    from models import MediaObject
    for o in MediaObject.query.all():
        if o.category in totals:
            totals[o.category] += (o.size_bytes or 0)
    labels = list(totals.keys())
    vals = [round(totals[k] / 1024 ** 2, 2) for k in labels]  # МБ
    fig, ax = plt.subplots(figsize=(6, 3.5))
    ax.bar(labels, vals, color="#7a4ab0")
    ax.set_title("Объём по категориям, МБ")
    ax.set_ylabel("Объём, МБ")
    for i, v in enumerate(vals):
        ax.text(i, v + 0.3, f"{v:.1f}", ha="center", fontsize=8)
    return _save(fig, "volume_dynamics.png", app)


def _age_chart(app, m):
    age = m["age"]
    fig, ax = plt.subplots(figsize=(4, 3))
    bars = ["Средний", "Максимальный"]
    vals = [age["avg"] / 365, age["max"] / 365]
    ax.bar(bars, vals, color=["#2f7d4f", "#b0684a"])
    ax.set_title("Возраст данных, лет")
    ax.set_ylabel("Лет")
    for i, v in enumerate(vals):
        ax.text(i, v + 0.1, f"{v:.1f}", ha="center")
    return _save(fig, "age.png", app)