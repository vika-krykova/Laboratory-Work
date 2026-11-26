import json
import logging
import os

import pandas as pd

from pipeline.io import DB
from pipeline.run import main

TABLES = ["stg_ratings", "stg_movies", "metrics_daily", "ops_quarantine"]


def counts():
    db = DB(os.environ["DB_URL"])
    try:
        return {t: db.scalar(f"SELECT COUNT(*) FROM {t}") for t in TABLES}
    finally:
        db.close()


def test_end_to_end_and_rerun_is_idempotent(env):
    assert main(["--ds", "2026-01-01"]) == 0
    first = counts()
    assert first["stg_ratings"] > 0 and first["metrics_daily"] > 0
    assert main(["--ds", "2026-01-01"]) == 0
    assert counts() == first
    assert (env / "reports" / "dashboard.html").exists()


def test_metrics_log_has_required_fields(env, caplog):
    caplog.set_level(logging.INFO, logger="pipeline")
    main(["--ds", "2026-01-01"])
    events = [json.loads(r.getMessage()) for r in caplog.records
              if r.name == "pipeline" and r.getMessage().startswith("{")]
    done = [e for e in events if e["event"] == "task_finished"]
    assert {e["task"] for e in done} == {"collect", "clean", "enrich", "train", "load", "report"}
    for e in done:
        assert {"task", "rows_in", "rows_out", "duration_s", "status"} <= set(e)
        assert e["status"] == "success"


def test_missing_column_fails_and_keeps_db_clean(env):
    ratings = env / "src" / "ratings.csv"
    pd.read_csv(ratings).drop(columns=["rating"]).to_csv(ratings, index=False)
    assert main(["--ds", "2026-01-01"]) == 1
    db = DB(os.environ["DB_URL"])
    assert db.scalar("SELECT COUNT(*) FROM ops_alerts WHERE level='P1'") >= 1
    assert db.scalar("SELECT COUNT(*) FROM stg_ratings") == 0
    db.close()


def test_empty_source_gives_empty_result_not_success(env):
    (env / "src" / "ratings.csv").write_text("userId,movieId,rating,timestamp\n")
    assert main(["--ds", "2026-01-01"]) == 3


def test_quarantine_is_written_to_configured_data_dir(env):
    ratings = env / "src" / "ratings.csv"
    df = pd.read_csv(ratings)
    bad = pd.DataFrame([(1, 1, 9.0, 1_500_000_000)] * 3, columns=df.columns)
    pd.concat([df, bad], ignore_index=True).to_csv(ratings, index=False)
    assert main(["--ds", "2026-01-01"]) == 0
    q = pd.read_csv(env / "data" / "quarantine" / "2026-01-01" / "quarantine.csv")
    assert len(q) == 3 and set(q["reason"]) == {"rating_out_of_range"}
