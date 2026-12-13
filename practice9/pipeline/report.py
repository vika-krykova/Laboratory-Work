from __future__ import annotations

import html
import json

import pandas as pd

from pipeline import io as pio
from pipeline.monitor import log_event, task, utcnow

CSS = """body{font-family:system-ui,Arial,sans-serif;margin:24px;max-width:1100px;color:#222}
table{border-collapse:collapse;margin:8px 0 20px}td,th{border:1px solid #ccc;padding:4px 10px;text-align:right}
th{background:#f0f0f0}td:first-child,th:first-child{text-align:left}.ok{color:#0a7a2f}.bad{color:#b00020;font-weight:600}
.warn{color:#b26a00;font-weight:600}h2{margin-top:28px}small{color:#666}"""


def render_table(df: pd.DataFrame, status_col: str | None = None) -> str:
    if df.empty:
        return "<p><small>нет данных</small></p>"
    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in df.columns)
    rows = []
    for _, r in df.iterrows():
        cells = []
        for c in df.columns:
            v = "" if pd.isna(r[c]) else r[c]
            cls = ""
            if c == status_col:
                cls = ' class="ok"' if v == "success" else (' class="warn"' if v == "empty" else ' class="bad"')
            cells.append(f"<td{cls}>{html.escape(str(v))}</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return f"<table><tr>{head}</tr>{''.join(rows)}</table>"


@task("report")
def report(cfg: dict, ds: str) -> dict:
    db = pio.get_db()
    try:
        runs = db.query("SELECT run_id, task, status, started_at, duration_s, rows_in, rows_out, quarantined, message "
                        "FROM ops_task_runs WHERE ds = ? ORDER BY started_at DESC, task", (ds,))
        last_run = runs["run_id"].iloc[0] if len(runs) else None
        cur = runs[runs["run_id"] == last_run].drop(columns=["run_id", "message"]) if last_run else runs
        hist = db.query("SELECT ds, extra FROM ops_task_runs WHERE task='enrich' AND status='success' "
                        "ORDER BY started_at DESC LIMIT 14")
        quality = pd.DataFrame([{"ds": r.ds, **json.loads(r.extra)} for r in hist.itertuples()])
        if len(quality):
            quality = quality[["ds", "mean_rating", "share_rating_ge4", "n_users", "share_items_without_text"]]
        metrics = db.query("SELECT model, segment, metric, k, value, ci95, n_users FROM metrics_daily "
                           "WHERE dt = ? AND segment = 'all' ORDER BY metric, model", (ds,))
        counts = pd.DataFrame([(t, int(db.scalar(f"SELECT COUNT(*) FROM {t}")))
                               for t in ["stg_ratings", "stg_movies", "metrics_daily", "ops_quarantine"]],
                              columns=["таблица", "строк"])
        q = db.query("SELECT source, reason, COUNT(*) AS n FROM ops_quarantine WHERE dt = ? GROUP BY source, reason",
                     (ds,))
        alerts = db.query("SELECT ts, level, title, run_id FROM ops_alerts ORDER BY ts DESC LIMIT 10")
    finally:
        db.close()

    total_s = float(cur["duration_s"].fillna(0).sum()) if len(cur) else 0.0
    price = float(cfg["cost"]["cpu_hour_rub"])
    cost_txt = (f"{total_s:.0f} с CPU, около {total_s / 3600 * price:.3f} руб. за прогон при цене {price} руб./ч "
                f"(около {total_s / 3600 * price * 30:.2f} руб./мес при ежедневном запуске)")
    owners = pd.DataFrame(list(cfg["owners"].items()), columns=["задача", "владелец"])
    view = metrics.pivot_table(index=["model", "k"], columns="metric", values="value") if len(metrics) else metrics
    view = view.round(4).reset_index() if len(view) else view

    page = f"""<!doctype html><html lang="ru"><meta charset="utf-8"><title>Дашборд пайплайна {html.escape(ds)}</title>
<style>{CSS}</style><h1>Пайплайн рекомендаций, {html.escape(ds)}</h1>
<small>сформирован {utcnow()}, прогон {html.escape(str(last_run))}</small>
<h2>Последний прогон</h2>{render_table(cur, "status")}<p>Стоимость: {html.escape(cost_txt)}</p>
<h2>Метрики моделей (оценка на отложенных последних {cfg['recommend']['n_test']} взаимодействиях)</h2>{render_table(view)}
<h2>Карантин за {html.escape(ds)}</h2>{render_table(q)}
<h2>Качество данных во времени</h2>{render_table(quality)}
<h2>Состояние таблиц</h2>{render_table(counts)}
<h2>Последние алерты</h2>{render_table(alerts)}
<h2>Владельцы задач</h2>{render_table(owners)}</html>"""
    out = pio.reports_root(cfg)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"dashboard_{ds}.html").write_text(page, encoding="utf-8")
    (out / "dashboard.html").write_text(page, encoding="utf-8")
    log_event("report_written", status="info", path=str(out / "dashboard.html"), cost=cost_txt)
    return {"rows_in": len(runs), "rows_out": 1, "extra": {"cost_s": round(total_s, 1)}}
