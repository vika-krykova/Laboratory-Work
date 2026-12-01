import re
from typing import Optional


def parse_count(text: Optional[str]) -> Optional[int]:
    if not text:
        return None
    s = text.strip().replace('\xa0', '').replace(' ', '')
    m = re.fullmatch(r'([+\-−–]?)(\d+(?:[.,]\d+)?)([KkКк]|[MmМм])?', s)
    if not m:
        return None
    sign, num, suffix = m.groups()
    value = float(num.replace(',', '.'))
    if suffix:
        value *= 1000 if suffix in 'KkКк' else 1_000_000
    value = int(round(value))
    return -value if sign in ('-', '−', '–') else value


def parse_price(text: Optional[str]) -> Optional[float]:
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return float(text)
    cleaned = re.sub(r'[^\d.]', '', str(text).replace(',', ''))
    try:
        return float(cleaned) if cleaned else None
    except ValueError:
        return None


def parse_rating(text: Optional[str]) -> Optional[float]:
    if not text:
        return None
    m = re.search(r'(\d+(?:[.,]\d+)?)', text)
    return float(m.group(1).replace(',', '.')) if m else None
