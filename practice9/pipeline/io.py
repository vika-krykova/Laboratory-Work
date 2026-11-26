from __future__ import annotations

import os
import shutil
import sqlite3
from contextlib import contextmanager
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(os.environ.get("PIPELINE_HOME", Path(__file__).resolve().parents[1]))


def load_config(path=None) -> dict:
    path = Path(path or os.environ.get("PIPELINE_CONFIG", ROOT / "config.yaml"))
    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    for k, v in os.environ.items():
        if k.startswith("CFG__"):
            keys = k[5:].split("__")
            d = cfg
            for kk in keys[:-1]:
                d = d.setdefault(kk, {})
            d[keys[-1]] = yaml.safe_load(v)
    return cfg


def _abs(p: str) -> Path:
    p = Path(p)
    return p if p.is_absolute() else ROOT / p


def data_root(cfg: dict) -> Path:
    return _abs(cfg["paths"]["data_dir"])


def reports_root(cfg: dict) -> Path:
    return _abs(cfg["paths"]["reports_dir"])


def layer_dir(cfg: dict, layer: str, ds: str | None = None) -> Path:
    base = data_root(cfg) / layer
    return base / ds if ds else base


def write_partition(cfg: dict, layer: str, ds: str, writer) -> Path:
    final = layer_dir(cfg, layer, ds)
    final.parent.mkdir(parents=True, exist_ok=True)
    tmp = final.with_name(final.name + f".tmp{os.getpid()}")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    try:
        writer(tmp)
        old = final.with_name(final.name + ".old")
        shutil.rmtree(old, ignore_errors=True)
        if final.exists():
            final.rename(old)
        tmp.rename(final)
        shutil.rmtree(old, ignore_errors=True)
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return final


DDL = [
    """CREATE TABLE IF NOT EXISTS stg_ratings (user_id INTEGER, movie_id INTEGER, rating DOUBLE PRECISION,
       ts BIGINT, loaded_at TEXT, PRIMARY KEY (user_id, movie_id))""",
    """CREATE TABLE IF NOT EXISTS stg_movies (movie_id INTEGER PRIMARY KEY, title TEXT, genres TEXT,
       year DOUBLE PRECISION, n_ratings INTEGER, avg_rating DOUBLE PRECISION, tags TEXT, loaded_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS metrics_daily (dt TEXT, dataset TEXT, model TEXT, segment TEXT, metric TEXT,
       k INTEGER, value DOUBLE PRECISION, ci95 DOUBLE PRECISION, n_users INTEGER,
       PRIMARY KEY (dt, dataset, model, segment, metric, k))""",
    """CREATE TABLE IF NOT EXISTS ops_quarantine (dt TEXT, run_id TEXT, source TEXT, reason TEXT, payload TEXT)""",
    """CREATE TABLE IF NOT EXISTS ops_task_runs (run_id TEXT, task TEXT, ds TEXT, status TEXT, started_at TEXT,
       duration_s DOUBLE PRECISION, rows_in INTEGER, rows_out INTEGER, quarantined INTEGER, message TEXT,
       extra TEXT, PRIMARY KEY (run_id, task))""",
    """CREATE TABLE IF NOT EXISTS ops_alerts (ts TEXT, level TEXT, title TEXT, run_id TEXT, details TEXT)""",
]


class DB:
    def __init__(self, url: str | None = None):
        url = url or os.environ.get("DB_URL")
        if not url:
            raise RuntimeError("Не задана переменная окружения DB_URL (см. .env.example)")
        if url.startswith("sqlite"):
            path = url.split("sqlite:///", 1)[1]
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            self.kind, self.conn = "sqlite", sqlite3.connect(path, timeout=30)
        else:
            import psycopg2
            self.kind, self.conn = "pg", psycopg2.connect(url, connect_timeout=10)

    def _sql(self, sql: str) -> str:
        return sql.replace("?", "%s") if self.kind == "pg" else sql

    def execute(self, sql: str, params=()):
        cur = self.conn.cursor()
        cur.execute(self._sql(sql), params)
        return cur

    def query(self, sql: str, params=()) -> pd.DataFrame:
        cur = self.execute(sql, params)
        cols = [d[0] for d in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=cols)

    def scalar(self, sql: str, params=()):
        return self.execute(sql, params).fetchone()[0]

    def _insert_many(self, sql: str, rows: list):
        if not rows:
            return
        if self.kind == "pg":
            from psycopg2.extras import execute_values
            execute_values(self.conn.cursor(), sql.replace("(?)", "%s"), rows, page_size=5000)
        else:
            marks = "(" + ",".join("?" * len(rows[0])) + ")"
            self.conn.cursor().executemany(sql.replace("(?)", marks), rows)

    @staticmethod
    def _rows(df: pd.DataFrame) -> list:
        return df.astype(object).where(df.notna(), None).values.tolist()

    def upsert_df(self, table: str, df: pd.DataFrame, key: list[str]):
        cols = list(df.columns)
        upd = [c for c in cols if c not in key]
        sql = (f"INSERT INTO {table} ({','.join(cols)}) VALUES (?) ON CONFLICT ({','.join(key)}) "
               f"DO UPDATE SET {', '.join(f'{c}=EXCLUDED.{c}' for c in upd)}")
        self._insert_many(sql, self._rows(df))

    def replace_partition(self, table: str, df: pd.DataFrame, dt: str):
        self.execute(f"DELETE FROM {table} WHERE dt = ?", (dt,))
        cols = list(df.columns)
        self._insert_many(f"INSERT INTO {table} ({','.join(cols)}) VALUES (?)", self._rows(df))

    @contextmanager
    def tx(self):
        try:
            yield self
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    def close(self):
        self.conn.close()


def get_db(init: bool = True) -> DB:
    db = DB()
    if init:
        with db.tx():
            for stmt in DDL:
                db.execute(stmt)
    return db
