from __future__ import annotations

import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline.collect import generate_movielens

DS = "2026-01-01"
TABLES = ["stg_ratings", "metrics_daily", "ops_quarantine"]


class Env:
    def __init__(self, **overrides):
        self.tmp = Path(tempfile.mkdtemp(prefix="exp_"))
        self.src = self.tmp / "src"
        self.src.mkdir()
        for name, blob in generate_movielens(60, 90, 0).items():
            (self.src / name).write_bytes(blob)
        self.env = dict(os.environ, PIPELINE_HOME=str(ROOT), DB_URL=f"sqlite:///{self.tmp / 'exp.db'}",
                        CFG__source__mode="local", CFG__source__local_dir=str(self.src),
                        CFG__validation__min_rows="100", CFG__recommend__factors="8",
                        CFG__recommend__models="popular,content,svd,als",
                        CFG__source__backoff_s="0.2", PYTHONUNBUFFERED="1",
                        CFG__paths__data_dir=str(self.tmp / "data"), CFG__paths__reports_dir=str(self.tmp / "reports"))
        self.env.update({k: str(v) for k, v in overrides.items()})

    def run(self) -> tuple[int, list[dict], str]:
        p = subprocess.run([sys.executable, "-m", "pipeline.run", "--ds", DS], cwd=ROOT, env=self.env,
                           capture_output=True, text=True, timeout=300)
        events = []
        for line in p.stdout.splitlines():
            try:
                events.append(json.loads(line))
            except ValueError:
                pass
        return p.returncode, events, p.stdout + p.stderr

    def sql(self, q: str):
        import sqlite3
        con = sqlite3.connect(self.tmp / "exp.db")
        try:
            return con.execute(q).fetchall()
        except sqlite3.OperationalError:
            return []
        finally:
            con.close()

    def counts(self) -> dict:
        out = {}
        for t in TABLES:
            r = self.sql(f"SELECT COUNT(*) FROM {t}")
            out[t] = r[0][0] if r else 0
        return out

    def alerts(self, level="P1") -> int:
        r = self.sql(f"SELECT COUNT(*) FROM ops_alerts WHERE level='{level}'")
        return r[0][0] if r else 0

    def task_status(self, task: str) -> str:
        r = self.sql(f"SELECT status FROM ops_task_runs WHERE task='{task}' ORDER BY started_at DESC LIMIT 1")
        return r[0][0] if r else "-"


def fail_reason(events) -> str:
    for e in events:
        if e.get("event") in ("task_failed", "task_empty"):
            return str(e.get("reason", ""))[:160]
    return ""


class SlowHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        time.sleep(4)
        self.send_response(200)
        self.end_headers()

    def log_message(self, *a):
        pass


def main():
    results = []

    def record(n, broke, expected, actual, ok):
        results.append((n, broke, expected, actual, ok))
        print(f"[{'OK' if ok else 'FAIL'}] {n}. {broke} -> {actual}")


    e = Env()
    code, ev, _ = e.run()
    base = e.counts()
    record(0, "ничего (базовый прогон)", "успех, данные в базе", f"код {code}; строк: {base}", code == 0 and base["stg_ratings"] > 0)


    e = Env()
    pd.read_csv(e.src / "ratings.csv").drop(columns=["rating"]).to_csv(e.src / "ratings.csv", index=False)
    code, ev, _ = e.run()
    c = e.counts()
    record(1, "удалена колонка rating во входе", "падение на валидации схемы с понятным сообщением, в базу ничего не записано",
           f"код {code}; статус clean = {e.task_status('clean')}; причина: «{fail_reason(ev)}»; P1-алертов: {e.alerts()}; строк в stg_ratings: {c['stg_ratings']}",
           code == 1 and e.task_status("clean") == "failed_schema" and "rating" in fail_reason(ev) and e.alerts() >= 1 and c["stg_ratings"] == 0)


    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), SlowHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    e = Env(CFG__source__mode="download", CFG__source__url=f"http://127.0.0.1:{srv.server_port}/ml.zip",
            CFG__source__timeout_s=1, CFG__source__attempts=2)
    t0 = time.time()
    code, ev, _ = e.run()
    retries = sum(1 for x in ev if x.get("event") == "download_retry")
    srv.shutdown()
    record(2, "timeout 1 с (сервер отвечает за 4 с)", "ретраи, затем алерт; задача не зависает",
           f"код {code}; повторов скачивания: {retries}; P1-алертов: {e.alerts()}; завершилось за {time.time() - t0:.1f} с; "
           f"причина: «{fail_reason(ev)[:90]}…»", code == 1 and retries == 2 and e.alerts() >= 1)


    e = Env()
    e.run()
    before = e.counts()
    e.env.update(CFG__source__mode="download", CFG__source__url="http://127.0.0.1:9/ml.zip", CFG__source__attempts="3")
    code, ev, _ = e.run()
    retries = sum(1 for x in ev if x.get("event") == "download_retry")
    raw_ok = (e.tmp / "data" / "raw" / DS / "ratings.csv").exists()
    after = e.counts()
    record(3, "сеть недоступна (соединение отклонено)", "паузы и повторы, затем алерт; прежние данные не потеряны",
           f"код {code}; повторов: {retries}; P1-алертов: {e.alerts()}; строки до/после: {before['stg_ratings']}/{after['stg_ratings']}; "
           f"raw-слой цел: {raw_ok}", code == 1 and retries == 3 and after == before and raw_ok and e.alerts() >= 1)


    e = Env()
    e.run()
    first = e.counts()
    code, _, _ = e.run()
    second = e.counts()
    record(4, "запуск дважды подряд", "число строк не меняется", f"код {code}; после 1-го: {first}; после 2-го: {second}",
           code == 0 and first == second)


    e = Env()
    e.run()
    before = e.counts()
    (e.src / "ratings.csv").write_text("userId,movieId,rating,timestamp\n")
    code, ev, _ = e.run()
    after = e.counts()
    record(5, "ratings.csv пуст (только заголовок)", "алерт «пустой результат», а не «успех»; база не затерта",
           f"код {code} (3 = пустой результат); статус collect = {e.task_status('collect')}; P1-алертов: {e.alerts()}; "
           f"строки до/после: {before['stg_ratings']}/{after['stg_ratings']}",
           code == 3 and e.task_status("collect") == "empty" and e.alerts() >= 1 and before == after)


    e = Env()
    e.run()
    before = e.counts()
    df = pd.read_csv(e.src / "ratings.csv")
    df["rating"] = "1 234 ₽"
    df.to_csv(e.src / "ratings.csv", index=False)
    code, ev, _ = e.run()
    after = e.counts()
    record(6, "rating стал строкой «1 234 ₽»", "ошибка схемы до записи в базу",
           f"код {code}; статус clean = {e.task_status('clean')}; причина: «{fail_reason(ev)[:110]}»; "
           f"строки до/после: {before['stg_ratings']}/{after['stg_ratings']}",
           code == 1 and e.task_status("clean") == "failed_schema" and before == after)


    e = Env()
    df = pd.read_csv(e.src / "ratings.csv")
    bad = pd.DataFrame([(1, 1, 9.0, 1_500_000_000)] * 4 + [(2, None, 4.0, 1_500_000_000)] * 3 +
                       [(3, 5, 3.0, -7)] * 3, columns=df.columns)
    pd.concat([df, bad], ignore_index=True).to_csv(e.src / "ratings.csv", index=False)
    code, ev, _ = e.run()
    fin = next((x for x in ev if x.get("event") == "task_finished" and x.get("task") == "clean"), {})
    rows_in, rows_out, q = fin.get("rows_in", 0), fin.get("rows_out", 0), fin.get("quarantined", 0)
    dups = fin.get("duplicates_dropped", 0)
    in_db_q = e.counts()["ops_quarantine"]
    record(7, "10 битых строк среди корректных (рейтинг 9, пустой movieId, время < 0)",
           "корректные проходят, битые уходят в карантин, rows_in = rows_out + карантин + дубли",
           f"код {code}; rows_in={rows_in}, rows_out={rows_out}, карантин={q}, дубли={dups}; сумма {rows_out}+{q}+{dups}={rows_out + q + dups}; "
           f"в таблице ops_quarantine: {in_db_q}; в stg_ratings: {e.counts()['stg_ratings']}",
           code == 0 and q == 10 and rows_in == rows_out + q + dups and in_db_q == 10 and e.counts()["stg_ratings"] == rows_out)

    lines = ["# Проверка сбоями", "",
             f"Автоматически сформировано `scripts/experiments.py` ({time.strftime('%Y-%m-%d %H:%M')}). "
             "Стенд: SQLite + синтетический набор в формате MovieLens (60 пользователей, 90 фильмов), локальный запуск без Docker. "
             "Ту же таблицу нужно воспроизвести и на Postgres/Airflow в Docker (скриншоты — в README).", "",
             "| № | Что сломали | Что ожидали | Что получили | Итог |", "|---|---|---|---|---|"]
    for n, broke, exp, act, ok in results:
        lines.append(f"| {n} | {broke} | {exp} | {act.replace('|', '/')} | {'✅' if ok else '❌'} |")
    out = ROOT / "docs" / "experiments.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nзаписано: {out}")
    return 0 if all(r[4] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
