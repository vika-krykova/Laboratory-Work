import pandas as pd
import pytest

from pipeline.clean import clean_ratings
from pipeline.schemas import EmptyResult, SchemaError, check_columns, parse_numeric, validate_frame

NOW = 1_700_000_000
COLUMNS = ["userId", "movieId", "rating", "timestamp"]


def good_ratings():
    return pd.DataFrame({"userId": [1, 2], "movieId": [10, 10], "rating": [4.0, 3.5], "timestamp": [1, 2]})


def test_missing_column_fails_with_clear_message():
    df = pd.DataFrame({"userId": ["1"], "movieId": ["2"], "timestamp": ["3"]})
    with pytest.raises(SchemaError, match="нет обязательных колонок"):
        clean_ratings(df, 0.5, NOW)


def test_check_columns_names_the_missing_column():
    with pytest.raises(SchemaError, match="rating"):
        check_columns(pd.DataFrame({"userId": [1]}), ["userId", "rating"], "raw/ratings.csv")


def test_empty_dataframe_fails_with_empty_input():
    with pytest.raises(EmptyResult, match="EMPTY_INPUT"):
        clean_ratings(pd.DataFrame(columns=COLUMNS), 0.5, NOW)


def test_empty_dataframe_without_columns_is_empty_input():
    with pytest.raises(EmptyResult, match="пустой результат"):
        clean_ratings(pd.DataFrame(), 0.5, NOW)


def test_string_instead_of_number_is_schema_error():
    df = pd.DataFrame({"userId": ["1", "2", "3"], "movieId": ["4", "5", "6"],
                       "rating": ["плохо", "хорошо", "отлично"], "timestamp": ["7", "8", "9"]})
    with pytest.raises(SchemaError, match="не числа"):
        clean_ratings(df, 0.5, NOW)


def test_few_bad_values_are_not_schema_change():
    s = pd.Series(["1"] * 99 + ["oops"])
    _, _, bad = parse_numeric(s, "rating", 0.5)
    assert bad.sum() == 1


def test_output_contract_rating_out_of_range():
    with pytest.raises(SchemaError, match="вне диапазона"):
        validate_frame(good_ratings().assign(rating=[4.0, 9.0]), "ratings")


def test_output_contract_duplicate_key():
    df = pd.concat([good_ratings(), good_ratings().iloc[[0]]])
    with pytest.raises(SchemaError, match="уникальность"):
        validate_frame(df, "ratings")


def test_output_contract_wrong_type():
    with pytest.raises(SchemaError):
        validate_frame(good_ratings().assign(rating=["a", "b"]), "ratings")


def test_output_contract_empty_frame():
    with pytest.raises(EmptyResult):
        validate_frame(pd.DataFrame(columns=COLUMNS), "ratings")
