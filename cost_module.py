"""Расчёт стоимости и энергопотребления хранения (п. 1.14).

Используются пользовательские удельные показатели, хранящиеся в нереляционном
хранилище: стоимость 1 ГБ в месяц, потребление энергии на 1 ГБ в месяц (кВт·ч).
Показывается, какая доля приходится на избыточные и неактуальные данные.
"""

from norel import table

# Значения по умолчанию и источник (приводятся в пояснительной записке).
DEFAULT_COST_PER_GB = 0.42     # у.е./ГБ/мес
DEFAULT_ENERGY_PER_GB = 0.18   # кВт·ч/ГБ/мес


def get_config():
    tbl = table("cost_config")
    row = tbl.all()[-1] if tbl.all() else {}
    return {
        "cost_per_gb": float(row.get("cost_per_gb", DEFAULT_COST_PER_GB)),
        "energy_per_gb": float(row.get("energy_per_gb", DEFAULT_ENERGY_PER_GB)),
    }


def set_config(cost_per_gb, energy_per_gb):
    tbl = table("cost_config")
    tbl.insert({"cost_per_gb": float(cost_per_gb),
                "energy_per_gb": float(energy_per_gb)})
    return get_config()


def _to_gb(byts):
    return (byts or 0) / (1024 ** 3)


def compute(metrics):
    cfg = get_config()
    total_bytes = metrics["volume"]
    dup_bytes = metrics["duplicated_wasted"]
    dark_bytes = metrics["dark_volume"]
    compress_bytes = (metrics["compressibility"]["total_original"] -
                      metrics["compressibility"]["total_compressed"])

    total_gb = _to_gb(total_bytes)
    dup_gb = _to_gb(dup_bytes)
    dark_gb = _to_gb(dark_bytes)
    comp_gb = _to_gb(compress_bytes)

    cost_total = total_gb * cfg["cost_per_gb"]
    energy_total = total_gb * cfg["energy_per_gb"]
    cost_waste = (dup_gb + dark_gb) * cfg["cost_per_gb"]
    energy_waste = (dup_gb + dark_gb) * cfg["energy_per_gb"]
    cost_potential_save = (dup_gb + dark_gb + comp_gb) * cfg["cost_per_gb"]
    energy_potential_save = (dup_gb + dark_gb + comp_gb) * cfg["energy_per_gb"]

    return {
        "cfg": cfg,
        "total_gb": round(total_gb, 3),
        "dup_gb": round(dup_gb, 3),
        "dark_gb": round(dark_gb, 3),
        "comp_gb": round(comp_gb, 3),
        "cost_total": round(cost_total, 2),
        "energy_total": round(energy_total, 2),
        "cost_waste": round(cost_waste, 2),
        "energy_waste": round(energy_waste, 2),
        "cost_potential_save": round(cost_potential_save, 2),
        "energy_potential_save": round(energy_potential_save, 2),
        "waste_share_pct": round((dup_gb + dark_gb) / total_gb * 100, 2) if total_gb else 0.0,
    }