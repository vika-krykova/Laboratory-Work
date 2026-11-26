from __future__ import annotations

import datetime as dt
import json
import logging
import os
import sys
import time
import traceback

from pipeline import io as pio
from pipeline.schemas import EmptyResult, SchemaError, TransientError

log = logging.getLogger("pipeline")
ctx: dict = {"run_id": None}


def utcnow() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def new_run_id() -> str:
    return "manual__" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S")


def setup_logging() -> None:
    root = logging.getLogger()
    log.setLevel(logging.INFO)
    if root.handlers:
        log.propagate = True
        return
    if not log.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("%(message)s"))
        log.addHandler(handler)
        log.propagate = False


def log_event(event: str, level: str = "info", **fields) -> None:
    rec = {"ts": utcnow(), "level": level.upper(), "event": event, "run_id": ctx.get("run_id"), **fields}
    getattr(log, level)(json.dumps(rec, ensure_ascii=False, default=str))


def send_chat(text: str) -> None:
    import requests
    try:
        token, chat = os.environ.get("ALERT_TELEGRAM_TOKEN"), os.environ.get("ALERT_TELEGRAM_CHAT_ID")
        hook = os.environ.get("ALERT_WEBHOOK_URL")
        if token and chat:
            requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                          json={"chat_id": chat, "text": text[:3500]}, timeout=5)
        elif hook:
            requests.post(hook, json={"text": text[:3500]}, timeout=5)
        else:
            log_event("alert_chat_not_configured", level="warning")
    except Exception as e:
        log_event("alert_chat_failed", level="warning", error=repr(e))


def alert(level: str, title: str, **details) -> None:
    run_id = ctx.get("run_id")
    log_event("alert", level="error" if level in ("P1", "P2") else "warning", status="alert", severity=level,
              title=title, **details)
    try:
        db = pio.get_db()
        with db.tx():
            db.execute("INSERT INTO ops_alerts (ts, level, title, run_id, details) VALUES (?,?,?,?,?)",
                       (utcnow(), level, title, run_id, json.dumps(details, ensure_ascii=False, default=str)))
        db.close()
    except Exception as e:
        log_event("alert_db_failed", level="warning", error=repr(e))
    if level in ("P1", "P2"):
        send_chat(f"[{level}] {title}\nrun_id: {run_id}\n" + "\n".join(f"{k}: {v}" for k, v in details.items()))


def alerts_for_run(run_id: str) -> int:
    try:
        db = pio.get_db()
        n = db.scalar("SELECT COUNT(*) FROM ops_alerts WHERE run_id = ? AND level IN ('P1','P2')", (run_id,))
        db.close()
        return int(n)
    except Exception:
        return 0


def notify_failure(**context) -> None:
    from airflow.exceptions import AirflowFailException
    dag_run = context["dag_run"]
    ctx["run_id"] = dag_run.run_id
    setup_logging()
    bad = [(ti.task_id, str(ti.state)) for ti in dag_run.get_task_instances()
           if ti.task_id != "notify" and str(ti.state) in ("failed", "upstream_failed")]
    failed = [t for t, s in bad if s == "failed"] or [t for t, _ in bad]
    if alerts_for_run(dag_run.run_id) == 0:
        alert("P1", "Пайплайн завершился с ошибкой", dag=dag_run.dag_id, ds=context.get("ds"),
              failed_tasks=",".join(failed))
    else:
        log_event("notify_skipped_duplicate", status="failed", failed_tasks=",".join(failed))
    raise AirflowFailException("Прогон завершился с ошибкой: " + ", ".join(failed))


def record(run_id, name, ds, status, started, duration, m, msg) -> None:
    try:
        db = pio.get_db()
        with db.tx():
            db.execute("DELETE FROM ops_task_runs WHERE run_id = ? AND task = ?", (run_id, name))
            db.execute("INSERT INTO ops_task_runs (run_id, task, ds, status, started_at, duration_s, rows_in, rows_out,"
                       " quarantined, message, extra) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                       (run_id, name, ds, status, started, round(duration, 2), m.get("rows_in"), m.get("rows_out"),
                        m.get("quarantined", 0), (msg or "")[:500], json.dumps(m.get("extra", {}), default=str)))
        db.close()
    except Exception as e:
        log_event("metrics_not_saved", level="warning", task=name, error=repr(e))


def airflow_fail(msg: str):
    if not os.environ.get("AIRFLOW_CTX_DAG_ID"):
        return None
    from airflow.exceptions import AirflowFailException
    return AirflowFailException(msg)


def task(name: str):
    def deco(fn):
        def wrapper(**context):
            cfg = pio.load_config()
            ds = context.get("ds") or dt.date.today().isoformat()
            run_id = context.get("run_id") or new_run_id()
            ctx["run_id"] = run_id
            setup_logging()
            started, t0 = utcnow(), time.monotonic()
            log_event("task_started", task=name, ds=ds, status="running")
            try:
                m = fn(cfg, ds) or {}
            except EmptyResult as e:
                dur = time.monotonic() - t0
                log_event("task_empty", level="error", task=name, ds=ds, status="empty", reason=str(e),
                          rows_in=0, rows_out=0, duration_s=round(dur, 2))
                record(run_id, name, ds, "empty", started, dur, {"rows_in": 0, "rows_out": 0}, str(e))
                alert("P1", f"Пустой результат в задаче {name}", ds=ds, reason=str(e))
                raise (airflow_fail(str(e)) or e)
            except SchemaError as e:
                dur = time.monotonic() - t0
                log_event("task_failed", level="error", task=name, ds=ds, status="failed_schema", reason=str(e),
                          duration_s=round(dur, 2))
                record(run_id, name, ds, "failed_schema", started, dur, {}, str(e))
                raise (airflow_fail(str(e)) or e)
            except Exception as e:
                dur = time.monotonic() - t0
                log_event("task_failed", level="error", task=name, ds=ds, status="failed", kind=type(e).__name__,
                          reason=str(e), duration_s=round(dur, 2), traceback=traceback.format_exc(limit=5))
                record(run_id, name, ds, "failed", started, dur, {}, f"{type(e).__name__}: {e}")
                raise
            dur = time.monotonic() - t0
            log_event("task_finished", task=name, ds=ds, status="success", rows_in=m.get("rows_in"),
                      rows_out=m.get("rows_out"), quarantined=m.get("quarantined", 0), duration_s=round(dur, 2),
                      **m.get("extra", {}))
            record(run_id, name, ds, "success", started, dur, m, "")
            return {"rows_in": m.get("rows_in"), "rows_out": m.get("rows_out")}

        wrapper.__name__ = name
        return wrapper
    return deco
