from __future__ import annotations

import pandas as pd

from pipeline import io as pio
from pipeline.monitor import task
from pipeline.schemas import check_not_empty, validate_frame


def build_items(ratings: pd.DataFrame, movies: pd.DataFrame, tags: pd.DataFrame) -> pd.DataFrame:
    agg = ratings.groupby("movieId")["rating"].agg(n_ratings="size", avg_rating="mean").reset_index()
    items = movies.merge(agg, on="movieId", how="left")
    items["n_ratings"] = items["n_ratings"].fillna(0).astype("int64")
    items["avg_rating"] = items["avg_rating"].round(4)
    items["year"] = pd.to_numeric(items["title"].str.extract(r"\((\d{4})\)\s*$")[0], errors="coerce")
    if len(tags):
        tag_text = tags.groupby("movieId")["tag"].apply(lambda s: " ".join(sorted(set(s))))
    else:
        tag_text = pd.Series(dtype=str)
    items["tags"] = items["movieId"].map(tag_text).fillna("")
    clean_title = items["title"].str.replace(r"\(\d{4}\)\s*$", "", regex=True).str.strip()
    items["text"] = (clean_title + " " + items["genres"].str.replace("|", " ", regex=False) + " "
                     + items["tags"]).str.strip()
    cols = ["movieId", "title", "genres", "year", "n_ratings", "avg_rating", "tags", "text"]
    return items[cols].sort_values("movieId").reset_index(drop=True)


@task("enrich")
def enrich(cfg: dict, ds: str) -> dict:
    st = pio.layer_dir(cfg, "staging", ds)
    ratings = pd.read_csv(st / "ratings.csv")
    movies = pd.read_csv(st / "movies.csv", keep_default_na=False)
    tags = pd.read_csv(st / "tags.csv", keep_default_na=False)
    check_not_empty(ratings, "staging/ratings.csv")
    check_not_empty(movies, "staging/movies.csv")
    items = build_items(ratings, movies, tags)
    validate_frame(items, "items")
    pio.write_partition(cfg, "enriched", ds, lambda tmp: items.to_csv(tmp / "items.csv", index=False))

    quality = {"mean_rating": round(float(ratings["rating"].mean()), 4),
               "share_rating_ge4": round(float((ratings["rating"] >= 4).mean()), 4),
               "n_users": int(ratings["userId"].nunique()),
               "share_items_without_ratings": round(float((items["n_ratings"] == 0).mean()), 4),
               "share_items_without_text": round(float((items["text"].str.strip() == "").mean()), 4)}
    return {"rows_in": len(movies), "rows_out": len(items), "extra": quality}
