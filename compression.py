"""Ядро предметной области: сравнение алгоритмов сжатия для медиафайлов.

Проводит бенчмарк доступных алгоритмов сжатия на реальном содержимом
медиафайла, вычисляет объём, коэффициент сжатия, время сжатия/распаковки
и агрегированный скор качества (взвешенная свёртка), на основе которого
выдаётся рекомендация для каждого файла/категории.

Доступные алгоритмы (стандартная библиотека Python):
  - gzip   (Zlib/Deflate, уровни 1..9)
  - bz2    (BWT, уровни 1..9)
  - lzma   (LZMA2/XZ, preset 0..9)
  - zlib   (простой Deflate, уровни 1..9)
  - zip    (контейнер DEFLATE, аналогично gzip)

Для имитации «медиа-контента» используются файлы в каталоге архива;
в реальных системах медиа уже сжаты, поэтому выбираемый алгоритм часто
определяется соотношением «сжатие vs скорость» на соответствующих типах.
"""

import bz2
import gzip
import lzma
import time
import zlib

# Таксономия встроенных кодеков. Каждый кандидат возвращает bytes и время.
# Используются разные уровни, чтобы продемонстрировать компромисс характеристики.
_CANDIDATES = {
    "gzip-6": lambda b: gzip.compress(b, compresslevel=6),
    "gzip-9": lambda b: gzip.compress(b, compresslevel=9),
    "bz2-9": lambda b: bz2.compress(b, compresslevel=9),
    "lzma-6": lambda b: lzma.compress(b, preset=6),
    "lzma-9": lambda b: lzma.compress(b, preset=9),
    "zlib-9": lambda b: zlib.compress(b, level=9),
}

_DECOMPRESS = {
    "gzip-6": gzip.decompress,
    "gzip-9": gzip.decompress,
    "bz2-9": bz2.decompress,
    "lzma-6": lzma.decompress,
    "lzma-9": lzma.decompress,
    "zlib-9": zlib.decompress,
}

# Веса для интегральной оценки качества (обоснование в пояснительной записке):
#   ratio_w  — важность коэффициента сжатия (экономия места)
#   ctime_w  — важность времени сжатия (энергопотребление, оперативность)
#   dtime_w  — важность времени распаковки
#   energy_w — важность потребления энергии алгоритмом
RATIO_W = 0.50
CTIME_W = 0.20
DTIME_W = 0.20
ENERGY_W = 0.10

ENERGY_PER_SEC_WATT = 65.0  # Вт — усреднённая мощность ЦП под нагрузкой (обоснование в записке)


def run_benchmark(data: bytes, sample_limit=4 * 1024 * 1024):
    """Проводит бенчмарк всех алгоритмов на переданных данных.

    Возвращает список словарей с деталями по каждому алгоритму,
    отсортированных по убыванию качества (score).
    """
    if not data:
        return []
    payload = data[:sample_limit]  # ограничиваем выборку для скорости
    n = len(payload)
    results = []
    ratios, ctimes, dtimes, energies = [], [], [], []
    for name, comp in _CANDIDATES.items():
        t0 = time.perf_counter()
        try:
            compressed = comp(payload)
        except Exception:
            continue
        ctime = time.perf_counter() - t0
        t1 = time.perf_counter()
        try:
            restored = _DECOMPRESS[name](compressed)
            dtime = time.perf_counter() - t1
        except Exception:
            dtime = 0.0
        ratio = n / max(len(compressed), 1)
        energy = ctime * ENERGY_PER_SEC_WATT / 3600  # кВт·ч
        results.append({
            "algorithm": name,
            "original_size": n,
            "compressed_size": len(compressed),
            "ratio": round(ratio, 3),
            "reduction_pct": round((1 - len(compressed) / n) * 100, 2),
            "compress_sec": round(ctime, 5),
            "decompress_sec": round(dtime, 5),
            "energy_kwh": round(energy, 8),
            "restored_ok": restored == payload,
        })
        ratios.append(ratio)
        ctimes.append(ctime)
        dtimes.append(dtime)
        energies.append(energy)

    if not results:
        return []

    best_ratio = max(ratios)
    min_ctime = min(ctimes)
    min_dtime = min(dtimes)
    min_energy = min(energies)
    for r in results:
        c_gain = min_ctime / max(r["compress_sec"], 1e-9)
        d_gain = min_dtime / max(r["decompress_sec"], 1e-9)
        e_gain = min_energy / max(r["energy_kwh"], 1e-9)
        ratio_gain = r["ratio"] / max(best_ratio, 1e-9)
        score = (RATIO_W * ratio_gain + CTIME_W * c_gain +
                 DTIME_W * d_gain + ENERGY_W * e_gain)
        r["score"] = round(score, 4)
    results.sort(key=lambda x: x["score"], reverse=True)
    for i, r in enumerate(results, 1):
        r["rank"] = i
    return results


def recommend(benchmark_results):
    """Возвращает лучший алгоритм и ожидаемый эффект (высвобождаемый объём)."""
    if not benchmark_results:
        return None
    best = benchmark_results[0]
    return {
        "algorithm": best["algorithm"],
        "score": best["score"],
        "ratio": best["ratio"],
        "reduction_pct": best["reduction_pct"],
        "compressed_size": best["compressed_size"],
        "energy_kwh": best["energy_kwh"],
        "expected_savings_pct": best["reduction_pct"],
    }


def compress_with(data: bytes, algorithm: str, sample_limit=8 * 1024 * 1024):
    """Сжимает данные выбранным алгоритмом (для применения в архиве)."""
    payload = data[:sample_limit]
    if algorithm == "gzip-6":
        return gzip.compress(payload, compresslevel=6)
    if algorithm == "gzip-9":
        return gzip.compress(payload, compresslevel=9)
    if algorithm == "bz2-9":
        return bz2.compress(payload, compresslevel=9)
    if algorithm == "lzma-6":
        return lzma.compress(payload, preset=6)
    if algorithm == "lzma-9":
        return lzma.compress(payload, preset=9)
    if algorithm == "zlib-9":
        return zlib.compress(payload, level=9)
    return payload