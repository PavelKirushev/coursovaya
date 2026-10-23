"""Маршруты анализа: выбор алгоритма сжатия (ядро темы), метрики, визуализация."""

import os
import time

from flask import (Blueprint, render_template, request, redirect, url_for,
                   flash, g, current_app)

from extensions import db
from models import MediaObject, STATUS_DELETED
from compression import run_benchmark, recommend, compress_with
from metrics import (aggregate_metrics, recommendations, human_size,
                     save_metrics_snapshot, history)
from context import require_role, audit
from norel import table
from charts import charts_for

bp = Blueprint("analysis", __name__)


@bp.route("/benchmark")
@require_role("steward", "admin", "owner", "auditor")
def benchmark():
    """Бенчмарк алгоритмов сжатия по категориям (сводный)."""
    results, summary = benchmark_by_category()
    return render_template("benchmark.html", results=results, summary=summary)


def summary_of_category(bench_list):
    if not bench_list:
        return None
    best = bench_list[0]
    total_orig = sum(b["original_size"] for b in bench_list)
    total_comp = sum(b["compressed_size"] for b in bench_list)
    return {
        "best_algorithm": best["algorithm"],
        "best_score": best["score"],
        "best_ratio": best["ratio"],
        "reduction_pct": round((1 - total_comp / max(total_orig, 1)) * 100, 2),
        "files_tested": len(bench_list),
        "total_original": total_orig,
        "total_compressed": total_comp,
        "energy_sum_kwh": round(sum(b["energy_kwh"] for b in bench_list), 6),
    }


def benchmark_by_category():
    cats = ["video", "audio", "image", "text", "document"]
    per_cat = {c: [] for c in cats}
    for cat in cats:
        # берём до 5 файлов категории для выборки
        objs = (MediaObject.query
                .filter(MediaObject.category == cat,
                        MediaObject.status != STATUS_DELETED)
                .limit(5).all())
        for o in objs:
            data = _read_file(o)
            if data is None:
                continue
            bench = run_benchmark(data)
            if bench:
                per_cat[cat].append(bench)
        # сохраняем сводку конкурса по категории (нереляционное хранилище)
        if per_cat[cat]:
            best = per_cat[cat][0][0]
            bench_tbl = table("benchmarks")
            bench_tbl.remove(__import__("tinydb").Query().category == cat)
            bench_tbl.insert({"category": cat, "best_algorithm": best["algorithm"],
                              "best_score": best["score"], "ratio": best["ratio"],
                              "reduction_pct": best["reduction_pct"]})
    # сводки категорий
    summary = {}
    for cat in cats:
        if per_cat[cat]:
            summary[cat] = summary_of_category([b[0] for b in per_cat[cat]])
        else:
            summary[cat] = None
    return per_cat, summary


def _read_file(obj, limit=4 * 1024 * 1024):
    path = obj.path
    if not path or not os.path.isfile(path):
        return None
    try:
        with open(path, "rb") as f:
            return f.read(limit)
    except OSError:
        return None


@bp.route("/benchmark/<int:oid>")
@require_role("steward", "admin", "owner", "auditor")
def benchmark_file(oid):
    obj = MediaObject.query.get_or_404(oid)
    data = _read_file(obj)
    if data is None:
        flash("Файл недоступен на диске — бенчмарк невозможен.", "warning")
        return redirect(url_for("data.catalog"))
    results = run_benchmark(data)
    rec = recommend(results)
    return render_template("benchmark_file.html", obj=obj, results=results,
                           rec=rec, human_size=human_size)


@bp.route("/benchmark/apply/<int:oid>", methods=["POST"])
@require_role("steward", "admin")
def apply_compression(oid):
    obj = MediaObject.query.get_or_404(oid)
    data = _read_file(obj)
    if data is None:
        flash("Файл недоступен на диске.", "warning")
        return redirect(url_for("data.catalog"))
    bench = run_benchmark(data)
    rec = recommend(bench)
    if not rec:
        flash("Не удалось определить оптимальный алгоритм.", "danger")
        return redirect(url_for("analysis.benchmark_file", oid=oid))
    algo = rec["algorithm"]
    compressed = compress_with(data, algo)
    # Сохраняем результат применения в нереляционном хранилище
    tbl = table("applied_compression")
    tbl.insert({"object_id": oid, "name": obj.name, "algorithm": algo,
                "original_size": len(data), "compressed_size": len(compressed),
                "reduction_pct": rec["reduction_pct"],
                "energy_kwh": rec["energy_kwh"], "timestamp": time.time(),
                "user": g.user.username})
    audit("apply_compression", "MediaObject", oid,
          f"Применён алгоритм {algo} к {obj.name} (экономия {rec['reduction_pct']}%)")
    flash((f"К объекту применён алгоритм {algo}. Экономия объёма "
           f"{rec['reduction_pct']}%. Результат сохранён."), "success")
    return redirect(url_for("analysis.benchmark_file", oid=oid))


@bp.route("/metrics")
@require_role("owner", "steward", "admin", "auditor")
def metrics_page():
    metrics = aggregate_metrics(dark_days=365)
    recs = recommendations(metrics)
    hist = sorted(history(), key=lambda d: d.get("timestamp", 0))
    save_metrics_snapshot(current_app, metrics)
    return render_template("metrics.html", metrics=metrics, recs=recs,
                           human_size=human_size, hist=hist)


@bp.route("/visualization")
@require_role("owner", "steward", "admin", "auditor")
def visualization():
    charts = charts_for(current_app)
    return render_template("visualization.html", charts=charts)