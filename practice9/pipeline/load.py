from __future__ import annotations

import pandas as pd

from pipeline import io as pio
from pipeline.monitor import ctx, task, utcnow
from pipeline.schemas import SchemaError, check_not_empty, validate_frame


@task("load")
def load(cfg: dict, ds: str) -> dict:
    staging = pio.layer_dir(cfg, "staging", ds)
    ratings = pd.read_csv(staging / "ratings.csv")
    items = pd.read_csv(pio.layer_dir(cfg, "enriched", ds) / "items.csv", keep_default_na=False)
    items["year"] = pd.to_numeric(items["year"], errors="coerce")
    items["avg_rating"] = pd.to_numeric(items["avg_rating"], errors="coerce")
    metrics = pd.read_csv(pio.layer_dir(cfg, "results", ds) / "metrics.csv")
    quarantine = pd.read_csv(pio.layer_dir(cfg, "quarantine", ds) / "quarantine.csv", dtype=str, keep_default_na=False)

    check_not_empty(ratings, "staging/ratings.csv")
    validate_frame(ratings, "ratings")
    validate_frame(items, "items")
    validate_frame(metrics, "metrics")

    now = utcnow()
    stg_ratings = ratings.rename(columns={"userId": "user_id", "movieId": "movie_id", "timestamp": "ts"})
    stg_ratings = stg_ratings.assign(loaded_at=now)
    stg_movies = items.rename(columns={"movieId": "movie_id"}).assign(loaded_at=now)
    stg_movies = stg_movies[["movie_id", "title", "genres", "year", "n_ratings", "avg_rating", "tags", "loaded_at"]]
    if len(quarantine):
        payload = quarantine.drop(columns=["reason", "source"], errors="ignore").apply(
            lambda r: r.to_json(force_ascii=False), axis=1)
        q = pd.DataFrame({"dt": ds, "run_id": ctx.get("run_id"), "source": quarantine["source"],
                          "reason": quarantine["reason"], "payload": payload})
    else:
        q = pd.DataFrame(columns=["dt", "run_id", "source", "reason", "payload"])
    daily = metrics.rename(columns={"K": "k"}).assign(dt=ds)[
        ["dt", "dataset", "model", "segment", "metric", "k", "value", "ci95", "n_users"]]

    db = pio.get_db()
    try:
        with db.tx():
            db.upsert_df("stg_ratings", stg_ratings, ["user_id", "movie_id"])
            db.upsert_df("stg_movies", stg_movies, ["movie_id"])
            db.replace_partition("metrics_daily", daily, ds)
            db.replace_partition("ops_quarantine", q, ds)
            in_db = db.scalar("SELECT COUNT(*) FROM metrics_daily WHERE dt = ?", (ds,))
            if in_db != len(daily):
                raise SchemaError(f"после загрузки в партиции {ds} {in_db} строк вместо {len(daily)}")
            total_ratings = db.scalar("SELECT COUNT(*) FROM stg_ratings")
    finally:
        db.close()
    return {"rows_in": len(ratings), "rows_out": int(total_ratings), "quarantined": len(q),
            "extra": {"metrics_loaded": len(daily), "movies_loaded": len(stg_movies)}}
