"""Нереляционное хранилище на базе TinyDB (документная база данных, JSON).

Используется для хранения:
  - результатов бенчмарков алгоритмов сжатия (benchmarks),
  - рекомендаций по выбору алгоритма (recommendations),
  - журнала метрик экологичности во времени (metrics_history),
  - параметров стоимости и энергопотребления (cost_config),
  - служебной конфигурации приложения (config).
"""

import os
from threading import Lock

from tinydb import Query, TinyDB

_store = {}
_lock = Lock()


def _db(app):
    key = "nosql"
    with _lock:
        if key not in _store:
            path = app.config.get("NOSQL_PATH")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            _store[key] = TinyDB(path)
        return _store[key]


def init_norel(app):
    _db(app)
    cfg = _db(app).table("config")
    cfg.upsert({"key": "initialized", "value": True}, Query().key == "initialized")


def table(tname):
    return _db(__import__("flask").current_app).table(tname)