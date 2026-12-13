import pytest
from habr_news.utils import parse_count, parse_price, parse_rating


@pytest.mark.parametrize('raw,expected', [
    ('35K', 35000), ('1,2K', 1200), ('1.5M', 1500000), ('+12', 12), ('−3', -3),
    ('87', 87), ('', None), (None, None), ('abc', None),
])
def test_parse_count(raw, expected):
    assert parse_count(raw) == expected


@pytest.mark.parametrize('raw,expected', [
    ('$69.00', 69.0), ('$1,299.50', 1299.5), (' 5 ', 5.0), (None, None), ('free', None), ('', None),
])
def test_parse_price(raw, expected):
    assert parse_price(raw) == expected


def test_parse_price_never_returns_string():
    assert not isinstance(parse_price('n/a'), str)


@pytest.mark.parametrize('raw,expected', [
    ('Rated 4.00 out of 5', 4.0), ('3,5', 3.5), ('5', 5.0), (None, None), ('no rating', None),
])
def test_parse_rating(raw, expected):
    assert parse_rating(raw) == expected
