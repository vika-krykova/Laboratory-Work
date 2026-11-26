from __future__ import annotations

import pandas as pd


class SchemaError(Exception):
    pass


class EmptyResult(Exception):
    pass


class TransientError(Exception):
    pass


RAW_RATINGS = ["userId", "movieId", "rating", "timestamp"]
RAW_MOVIES = ["movieId", "title", "genres"]
RAW_TAGS = ["userId", "movieId", "tag", "timestamp"]

CONTRACTS = {
    "ratings": dict(cols={"userId": "int", "movieId": "int", "rating": "float", "timestamp": "int"},
                    nullable=set(), key=["userId", "movieId"], ranges={"rating": (0.5, 5.0)}),
    "movies": dict(cols={"movieId": "int", "title": "str", "genres": "str"},
                   nullable={"genres"}, key=["movieId"], ranges={}),
    "tags": dict(cols={"userId": "int", "movieId": "int", "tag": "str", "timestamp": "int"},
                 nullable=set(), key=[], ranges={}),
    "items": dict(cols={"movieId": "int", "title": "str", "genres": "str", "year": "float",
                        "n_ratings": "int", "avg_rating": "float", "tags": "str", "text": "str"},
                  nullable={"genres", "year", "avg_rating", "tags"}, key=["movieId"],
                  ranges={"avg_rating": (0.5, 5.0), "n_ratings": (0, 10 ** 9)}),
    "metrics": dict(cols={"dataset": "str", "model": "str", "segment": "str", "metric": "str", "K": "int",
                          "value": "float", "ci95": "float", "n_users": "int"},
                    nullable={"ci95"}, key=["dataset", "model", "segment", "metric", "K"],
                    ranges={"value": (0.0, 10 ** 9)}),
}


def check_not_empty(df: pd.DataFrame, name: str) -> None:
    if len(df) == 0:
        raise EmptyResult(f"EMPTY_INPUT: пустой результат, в {name} нет ни одной строки")


def check_columns(df: pd.DataFrame, required: list[str], name: str) -> None:
    missing = sorted(set(required) - set(df.columns))
    if missing:
        raise SchemaError(f"{name}: нет обязательных колонок {missing}; в файле есть {list(df.columns)}")


def parse_numeric(series: pd.Series, col: str, max_bad_share: float):
    text = series.astype("object")
    null = text.isna() | text.astype(str).str.strip().eq("")
    num = pd.to_numeric(text.where(~null), errors="coerce")
    bad = ~null & num.isna()
    share = float(bad.mean()) if len(series) else 0.0
    if share > max_bad_share:
        sample = text[bad].head(3).tolist()
        raise SchemaError(f"колонка '{col}': {share:.0%} значений не числа (ожидалось число), примеры: {sample}")
    return num, null, bad


def validate_frame(df: pd.DataFrame, name: str) -> None:
    c = CONTRACTS[name]
    check_columns(df, list(c["cols"]), name)
    extra = sorted(set(df.columns) - set(c["cols"]))
    if extra:
        raise SchemaError(f"{name}: лишние колонки {extra}")
    check_not_empty(df, name)
    for col, kind in c["cols"].items():
        s = df[col]
        if col not in c["nullable"] and s.isna().any():
            raise SchemaError(f"{name}.{col}: {int(s.isna().sum())} пустых значений в обязательном поле")
        ok = {"int": pd.api.types.is_integer_dtype(s),
              "float": pd.api.types.is_float_dtype(s) or pd.api.types.is_integer_dtype(s),
              "str": pd.api.types.is_string_dtype(s) or s.dtype == object}[kind]
        if not ok:
            raise SchemaError(f"{name}.{col}: ожидался тип {kind}, получен {s.dtype}")
        nn = s.dropna()
        if kind == "str" and len(nn) and not nn.map(lambda v: isinstance(v, str)).all():
            raise SchemaError(f"{name}.{col}: ожидались строки, найдены значения другого типа")
    for col, (lo, hi) in c["ranges"].items():
        s = df[col].dropna()
        if len(s) and ((s < lo).any() or (s > hi).any()):
            raise SchemaError(f"{name}.{col}: значения вне диапазона [{lo}, {hi}] (min={s.min()}, max={s.max()})")
    if c["key"] and df.duplicated(c["key"]).any():
        raise SchemaError(f"{name}: нарушена уникальность ключа {c['key']} "
                          f"({int(df.duplicated(c['key']).sum())} дублей)")
