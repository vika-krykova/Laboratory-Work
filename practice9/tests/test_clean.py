import pandas as pd
import pytest

from pipeline.clean import clean_movies, clean_ratings, clean_tags
from pipeline.enrich import build_items
from pipeline.schemas import SchemaError

NOW = 1_700_000_000


def raw(rows):
    return pd.DataFrame(rows, columns=["userId", "movieId", "rating", "timestamp"], dtype=str)


def test_bad_rows_go_to_quarantine_good_pass():
    df = raw([("1", "10", "4.0", "1000"),
              ("2", "10", "9.0", "1000"),
              ("3", "", "4.0", "1000"),
              ("4", "10", "3.5", "-5"),
              ("5", "11", "5.0", "1000")])
    good, q, dups = clean_ratings(df, 0.5, NOW)
    assert len(good) == 2 and len(q) == 3 and dups == 0
    assert set(q["reason"]) == {"rating_out_of_range", "null_value", "bad_timestamp"}
    assert len(good) + len(q) == len(df)


def test_duplicates_keep_latest():
    df = raw([("1", "10", "2.0", "100"), ("1", "10", "5.0", "200"), ("2", "10", "3.0", "100")])
    good, q, dups = clean_ratings(df, 0.5, NOW)
    assert dups == 1 and len(q) == 0
    assert good.loc[good.userId == 1, "rating"].iloc[0] == 5.0


def test_half_step_ratings_accepted_and_odd_steps_rejected():
    df = raw([("1", "1", "0.5", "10"), ("1", "2", "3.7", "10")])
    good, q, _ = clean_ratings(df, 0.5, NOW)
    assert len(good) == 1 and q["reason"].iloc[0] == "rating_out_of_range"


def test_movies_with_empty_title_and_duplicates():
    df = pd.DataFrame({"movieId": ["1", "1", "2", "x"], "title": ["A (2000)", "A copy", "", "B"],
                       "genres": ["Drama", "Drama", "Comedy", "Comedy"]})
    good, q, dups = clean_movies(df, 0.9)
    assert list(good["movieId"]) == [1] and dups == 1
    assert set(q["reason"]) == {"empty_title", "bad_movie_id"}


def test_tags_are_normalized_and_bad_rows_quarantined():
    df = pd.DataFrame({"userId": ["1", "2"], "movieId": ["5", "6"], "tag": [" Funny ", ""],
                       "timestamp": ["10", "11"]})
    good, q = clean_tags(df, 0.9)
    assert good["tag"].tolist() == ["funny"] and len(q) == 1


def test_enrich_builds_aggregates_and_text():
    ratings = pd.DataFrame({"userId": [1, 2], "movieId": [1, 1], "rating": [4.0, 2.0], "timestamp": [1, 2]})
    movies = pd.DataFrame({"movieId": [1, 2], "title": ["A (1999)", "B"], "genres": ["Drama|War", ""]})
    tags = pd.DataFrame({"userId": [1], "movieId": [1], "tag": ["classic"], "timestamp": [1]})
    items = build_items(ratings, movies, tags).set_index("movieId")
    assert items.loc[1, "n_ratings"] == 2 and items.loc[1, "avg_rating"] == 3.0
    assert items.loc[1, "year"] == 1999 and "classic" in items.loc[1, "text"]
    assert items.loc[2, "n_ratings"] == 0 and pd.isna(items.loc[2, "avg_rating"])


def test_missing_column_raises():
    with pytest.raises(SchemaError):
        clean_ratings(pd.DataFrame({"userId": ["1"], "movieId": ["2"], "timestamp": ["3"]}), 0.5, NOW)
