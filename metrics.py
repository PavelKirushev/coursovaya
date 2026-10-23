"""Расчёт метрик экологичности (озеленённости) данных медиаархива.

На основе монографии В.Г. Абашина «Экология данных» (п. 2.1) токсичность
раскладывается на составляющие; тема проекта — сравнительно-исследовательская
(выбор алгоритма сжатия), поэтому измеряются:

  - объёмные метрики: суммарный объём, распределение по категориям;
  - метрики избыточности: доля дубликатов (совпадение контрольных сумм),
    коэффициент сжимаемости (после применения рекомендуемого алгоритма);
  - метрики актуальности: доля «тёмных» данных (без обращений за период),
    средний/максимальный возраст;
  - метрики качества: доля записей с неполными обязательными полями.

Интегральный индекс экологичности данных (EDID) — взвешенная свёртка
обратных (оздоровительных) составляющих токсичности. Веса обоснованы в
пояснительной записке.
"""

from datetime import datetime, timezone

from models import MediaObject, STATUS_DELETED
from norel import table


def human_size(num):
    num = float(num or 0)
    for unit in ("Б", "КБ", "МБ", "ГБ", "ТБ"):
        if abs(num) < 1024.0:
            return f"{num:.2f} {unit}"
        num /= 1024.0
    return f"{num:.2f} ПБ"


def total_volume(exclude_deleted=True):
    q = MediaObject.query
    if exclude_deleted:
        q = q.filter(MediaObject.status != STATUS_DELETED)
    return sum((o.size_bytes or 0) for o in q.all())


def volume_by_category():
    from collections import OrderedDict
    res = OrderedDict()
    for o in MediaObject.query.filter(MediaObject.status != STATUS_DELETED).all():
        res[o.category] = res.get(o.category, 0) + (o.size_bytes or 0)
    return res


def count_by_category():
    from collections import OrderedDict
    res = OrderedDict()
    for o in MediaObject.query.filter(MediaObject.status != STATUS_DELETED).all():
        res[o.category] = res.get(o.category, 0) + 1
    return res


def duplicates_info():
    """Группы полных дубликатов (совпадение контрольной суммы)."""
    from collections import defaultdict
    groups = defaultdict(list)
    for o in MediaObject.query.filter(MediaObject.status != STATUS_DELETED).all():
        if o.checksum:
            groups[o.checksum].append(o)
    dup_groups = {k: v for k, v in groups.items() if len(v) > 1}
    wasted = sum((len(v) - 1) * (v[0].size_bytes or 0) for v in dup_groups.values())
    return dup_groups, wasted


def dark_data(days=365):
    cutoff = datetime.utcnow()
    from datetime import timedelta
    cutoff -= timedelta(days=days)
    rows = MediaObject.query.filter(
        MediaObject.status != STATUS_DELETED,
        MediaObject.accessed_date < cutoff).all()
    volume = sum((o.size_bytes or 0) for o in rows)
    return rows, volume


def age_stats():
    now = datetime.utcnow()
    from datetime import timedelta
    ages = []
    for o in MediaObject.query.filter(MediaObject.status != STATUS_DELETED).all():
        created = o.created_date or now
        ages.append(max((now - created).days, 0))
    if not ages:
        return {"avg": 0, "max": 0, "n": 0}
    return {"avg": round(sum(ages) / len(ages), 1), "max": max(ages), "n": len(ages)}


def quality_metrics():
    total = MediaObject.query.filter(MediaObject.status != STATUS_DELETED).count()
    if total == 0:
        return {"total": 0, "incomplete": 0, "pct": 0.0}
    incomplete = 0
    for o in MediaObject.query.filter(MediaObject.status != STATUS_DELETED).all():
        if not o.name or not o.category or o.size_bytes is None or not o.checksum:
            incomplete += 1
    return {"total": total, "incomplete": incomplete,
            "pct": round(incomplete / total * 100, 2)}


def compressibility_metrics(benchmarks_by_file=None):
    """Коэффициент сжимаемости: насколько сжимается архив рекомендуемым алгоритмом."""
    if not benchmarks_by_file:
        return {"total_original": 0, "total_compressed": 0, "ratio": 0.0,
                "reduction_pct": 0.0}
    total_orig = sum(b["original_size"] for b in benchmarks_by_file.values() if b)
    total_comp = sum(b["compressed_size"] for b in benchmarks_by_file.values() if b)
    if total_orig <= 0:
        return {"total_original": 0, "total_compressed": 0, "ratio": 0.0, "reduction_pct": 0.0}
    return {"total_original": total_orig, "total_compressed": total_comp,
            "ratio": round(total_orig / total_comp, 3),
            "reduction_pct": round((1 - total_comp / total_orig) * 100, 2)}


def aggregate_metrics(dark_days=365, benchmarks_by_file=None):
    """Собирает все группы метрик."""
    dup_groups, dup_wasted = duplicates_info()
    dark_rows, dark_vol = dark_data(dark_days)
    age = age_stats()
    quality = quality_metrics()
    compress = compressibility_metrics(benchmarks_by_file)
    total_v = total_volume()

    # Считаем нормализованные составляющие токсичности (0..1), где 1 — максимально «токсично».
    active = MediaObject.query.filter(MediaObject.status != STATUS_DELETED).count()
    # доля дубликатов (по числу объектов)
    dup_count = sum(len(v) - 1 for v in dup_groups.values())
    toxicity_dupl = (dup_count / active) if active else 0
    # доля тёмных данных по объёму
    toxicity_dark = (dark_vol / total_v) if total_v else 0
    # возраст: нормированный средний возраст (до 10 лет = 1)
    toxicity_age = min(age["avg"] / (10 * 365), 1.0)
    # качество: доля неполных записей
    toxicity_qual = quality["pct"] / 100.0
    # сжимаемость: чем выше доля высвобождаемого объёма, тем ниже неэффективность
    efficiency = compress["reduction_pct"] / 100.0 if compress else 0

    # Веса составляющих (обоснованы в пояснительной записке).
    W = {"dupl": 0.25, "dark": 0.30, "age": 0.15, "qual": 0.15, "eff": 0.15}
    toxicity = (W["dupl"] * toxicity_dupl + W["dark"] * toxicity_dark +
                W["age"] * toxicity_age + W["qual"] * toxicity_qual +
                W["eff"] * (1 - efficiency))
    edid = round(max(0.0, min(1.0, 1 - toxicity)) * 100, 2)

    return {
        "edid": edid,
        "toxicity": round(toxicity * 100, 2),
        "volume": total_v,
        "volume_human": human_size(total_v),
        "by_category": volume_by_category(),
        "count_by_category": count_by_category(),
        "duplicated_groups": len(dup_groups),
        "duplicated_wasted": dup_wasted,
        "duplicated_wasted_human": human_size(dup_wasted),
        "dark_count": len(dark_rows),
        "dark_volume": dark_vol,
        "dark_volume_human": human_size(dark_vol),
        "age": age,
        "quality": quality,
        "compressibility": compress,
        "components": {
            "dupl": round(toxicity_dupl * 100, 2),
            "dark": round(toxicity_dark * 100, 2),
            "age": round(toxicity_age * 100, 2),
            "qual": round(toxicity_qual * 100, 2),
            "eff": round((1 - efficiency) * 100, 2),
        },
    }


def save_metrics_snapshot(app, metrics, extra=None):
    """Сохраняет срез в нереляционную БД для построения динамики."""
    import time as _t
    tbl = table("metrics_history")
    doc = {"timestamp": _t.time(), "iso": datetime.now().isoformat(),
           "edid": metrics["edid"], "toxicity": metrics["toxicity"]}
    if extra:
        doc.update(extra)
    tbl.insert(doc)
    return doc


def history():
    return table("metrics_history").all()


def recommendations(metrics):
    """Формирует перечень практических рекомендаций с прогнозируемым эффектом."""
    recs = []
    if metrics["dark_count"] > 0:
        recs.append({
            "text": (f"Архивировать «тёмные» данные ({metrics['dark_count']} шт., "
                     f"{metrics['dark_volume_human']}) — освобождение объёма до "
                     f"{metrics['dark_volume_human']}."),
            "effect_human": metrics["dark_volume_human"],
            "effect_bytes": metrics["dark_volume"],
        })
    if metrics["duplicated_groups"] > 0:
        recs.append({
            "text": (f"Устранить дубликаты ({metrics['duplicated_groups']} групп, "
                     f"{metrics['duplicated_wasted_human']}) — повторное хранение "
                     f"тратит место."),
            "effect_human": metrics["duplicated_wasted_human"],
            "effect_bytes": metrics["duplicated_wasted"],
        })
    red = metrics["compressibility"]["reduction_pct"]
    if red > 0:
        recs.append({
            "text": (f"Применить рекомендуемые алгоритмы сжатия — высвобождение "
                     f"~{red}% объёма архива (коэффициент "
                     f"{metrics['compressibility']['ratio']})."),
            "effect_human": metrics["compressibility"]["total_original"] - metrics["compressibility"]["total_compressed"],
            "effect_bytes": metrics["compressibility"]["total_original"] - metrics["compressibility"]["total_compressed"],
        })
    if metrics["quality"]["incomplete"] > 0:
        recs.append({
            "text": f"Дополнить метаданные {metrics['quality']['incomplete']} записей — улучшение качества.",
            "effect_human": 0,
            "effect_bytes": 0,
        })
    return recs