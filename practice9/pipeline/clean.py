from __future__ import annotations

import time
from pathlib import Path

import pandas as pd

from pipeline import io as pio
from pipeline.monitor import alert, log_event, task
from pipeline.schemas import (EmptyResult, RAW_MOVIES, RAW_RATINGS, RAW_TAGS, check_columns, check_not_empty,
                              parse_numeric, validate_frame)


def clean_ratings(raw: pd.DataFrame, max_bad_share: float, now_ts: float):
    check_not_empty(raw, "raw/ratings.csv")
    check_columns(raw, RAW_RATINGS, "raw/ratings.csv")
    uid, uid_null, uid_bad = parse_numeric(raw["userId"], "userId", max_bad_share)
    mid, mid_null, mid_bad = parse_numeric(raw["movieId"], "movieId", max_bad_share)
    rat, rat_null, rat_bad = parse_numeric(raw["rating"], "rating", max_bad_share)
    ts, ts_null, ts_bad = parse_numeric(raw["timestamp"], "timestamp", max_bad_share)

    reason = pd.Series("", index=raw.index, dtype="object")

    def mark(mask, text):
        reason[mask & (reason == "")] = text

    mark(uid_null | mid_null | rat_null | ts_null, "null_value")
    mark(uid_bad | mid_bad | rat_bad | ts_bad, "not_a_number")
    mark((uid % 1 != 0) | (mid % 1 != 0) | (ts % 1 != 0), "not_integer_id")
    mark(~rat.between(0.5, 5.0) | (rat * 2 % 1 != 0), "rating_out_of_range")
    mark((ts <= 0) | (ts > now_ts + 86400), "bad_timestamp")

    bad = reason != ""
    quarantine = raw[bad].assign(reason=reason[bad], source="ratings")
    good = pd.DataFrame({"userId": uid[~bad].astype("int64"), "movieId": mid[~bad].astype("int64"),
                         "rating": rat[~bad].astype("float64"), "timestamp": ts[~bad].astype("int64")})
    before = len(good)
    good = good.sort_values(["timestamp", "userId", "movieId"]).drop_duplicates(["userId", "movieId"], keep="last")
    good = good.sort_values(["userId", "movieId"]).reset_index(drop=True)
    return good, quarantine, before - len(good)


def clean_movies(raw: pd.DataFrame, max_bad_share: float):
    check_not_empty(raw, "raw/movies.csv")
    check_columns(raw, RAW_MOVIES, "raw/movies.csv")
    mid, null, bad = parse_numeric(raw["movieId"], "movieId", max_bad_share)
    title = raw["title"].astype("object")
    empty_title = title.isna() | title.astype(str).str.strip().eq("")
    reason = pd.Series("", index=raw.index, dtype="object")
    reason[null | bad | (mid % 1 != 0)] = "bad_movie_id"
    reason[(reason == "") & empty_title] = "empty_title"
    bad_rows = reason != ""
    quarantine = raw[bad_rows].assign(reason=reason[bad_rows], source="movies")
    genres = raw["genres"].astype("object").where(raw["genres"].notna(), "")
    good = pd.DataFrame({"movieId": mid[~bad_rows].astype("int64"), "title": title[~bad_rows].astype(str).str.strip(),
                         "genres": genres[~bad_rows].astype(str)})
    before = len(good)
    good = good.drop_duplicates("movieId", keep="first").sort_values("movieId").reset_index(drop=True)
    return good, quarantine, before - len(good)


def clean_tags(raw: pd.DataFrame, max_bad_share: float):
    check_columns(raw, RAW_TAGS, "raw/tags.csv")
    uid, uid_null, uid_bad = parse_numeric(raw["userId"], "userId", max_bad_share)
    mid, mid_null, mid_bad = parse_numeric(raw["movieId"], "movieId", max_bad_share)
    ts, ts_null, ts_bad = parse_numeric(raw["timestamp"], "timestamp", max_bad_share)
    tag = raw["tag"].astype("object")
    empty = tag.isna() | tag.astype(str).str.strip().eq("")
    bad_rows = uid_null | uid_bad | mid_null | mid_bad | ts_null | ts_bad | empty
    quarantine = raw[bad_rows].assign(reason="bad_tag_row", source="tags")
    good = pd.DataFrame({"userId": uid[~bad_rows].astype("int64"), "movieId": mid[~bad_rows].astype("int64"),
                         "tag": tag[~bad_rows].astype(str).str.strip().str.lower(),
                         "timestamp": ts[~bad_rows].astype("int64")})
    return good.drop_duplicates().reset_index(drop=True), quarantine


@task("clean")
def clean(cfg: dict, ds: str) -> dict:
    raw_dir = pio.layer_dir(cfg, "raw", ds)
    v = cfg["validation"]
    ratings_raw = pd.read_csv(raw_dir / "ratings.csv", dtype=str)
    movies_raw = pd.read_csv(raw_dir / "movies.csv", dtype=str)
    tags_path = raw_dir / "tags.csv"
    tags_raw = pd.read_csv(tags_path, dtype=str) if tags_path.exists() else pd.DataFrame(columns=RAW_TAGS)
    rows_in = len(ratings_raw)

    ratings, q_r, dups = clean_ratings(ratings_raw, v["max_bad_share"], time.time())
    movies, q_m, dup_movies = clean_movies(movies_raw, v["max_bad_share"])
    if len(tags_raw):
        tags, q_t = clean_tags(tags_raw, v["max_bad_share"])
    else:
        tags, q_t = pd.DataFrame(columns=["userId", "movieId", "tag", "timestamp"]), pd.DataFrame()

    orphan = ~ratings["movieId"].isin(movies["movieId"])
    q_orphan = ratings[orphan].astype(str).assign(reason="orphan_movie", source="ratings")
    ratings = ratings[~orphan].reset_index(drop=True)
    tags = tags[tags["movieId"].isin(movies["movieId"])].reset_index(drop=True)

    quarantine = pd.concat([q_r, q_m, q_t, q_orphan], ignore_index=True).astype(str)
    q_total = len(quarantine)
    q_ratings = int((quarantine["source"] == "ratings").sum()) if q_total else 0
    share = q_ratings / max(rows_in, 1)

    validate_frame(ratings, "ratings")
    validate_frame(movies, "movies")
    if len(tags):
        validate_frame(tags, "tags")
    if len(ratings) < v["min_rows"]:
        raise EmptyResult(f"EMPTY_INPUT: пустой результат, после очистки осталось {len(ratings)} оценок, "
                          f"порог min_rows={v['min_rows']}")

    def write(tmp: Path):
        ratings.to_csv(tmp / "ratings.csv", index=False)
        movies.to_csv(tmp / "movies.csv", index=False)
        tags.to_csv(tmp / "tags.csv", index=False)

    pio.write_partition(cfg, "staging", ds, write)
    pio.write_partition(cfg, "quarantine", ds, lambda tmp: quarantine.to_csv(tmp / "quarantine.csv", index=False))

    reasons = quarantine["reason"].value_counts().to_dict() if q_total else {}
    log_event("quarantine_summary", status="info", total=q_total, ratings=q_ratings, share=round(share, 5),
              reasons=reasons)
    if share > v["warn_quarantine_share"]:
        alert("P3", "Доля карантина выше порога", share=round(share, 4), threshold=v["warn_quarantine_share"],
              reasons=reasons)
    return {"rows_in": rows_in, "rows_out": len(ratings), "quarantined": q_total,
            "extra": {"ratings_quarantined": q_ratings, "duplicates_dropped": dups,
                      "movie_duplicates_dropped": dup_movies, "quarantine_share": round(share, 5)}}
