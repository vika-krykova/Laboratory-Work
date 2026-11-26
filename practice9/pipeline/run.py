from __future__ import annotations

import argparse
import datetime as dt
import sys

from pipeline.clean import clean
from pipeline.collect import collect
from pipeline.enrich import enrich
from pipeline.load import load
from pipeline.monitor import alert, ctx, log_event, new_run_id, setup_logging
from pipeline.report import report
from pipeline.schemas import EmptyResult
from pipeline.train import train

TASKS = [("collect", collect), ("clean", clean), ("enrich", enrich), ("train", train), ("load", load),
         ("report", report)]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Запуск всего пайплайна одной командой без оркестратора")
    ap.add_argument("--ds", default=dt.date.today().isoformat(), help="логическая дата прогона, YYYY-MM-DD")
    ap.add_argument("--only", help="запустить только перечисленные задачи через запятую")
    args = ap.parse_args(argv)
    run_id = new_run_id()
    ctx["run_id"] = run_id
    setup_logging()
    only = set(args.only.split(",")) if args.only else None
    log_event("run_started", status="running", ds=args.ds, tasks=[n for n, _ in TASKS if not only or n in only])
    for name, fn in TASKS:
        if only and name not in only:
            continue
        try:
            fn(ds=args.ds, run_id=run_id)
        except EmptyResult:
            log_event("run_stopped", level="error", status="empty", task=name)
            return 3
        except Exception as e:
            alert("P1", f"Прогон остановлен: задача {name} упала", ds=args.ds, error=f"{type(e).__name__}: {e}")
            log_event("run_stopped", level="error", status="failed", task=name)
            return 1
    log_event("run_finished", status="success", ds=args.ds)
    return 0


if __name__ == "__main__":
    sys.exit(main())
