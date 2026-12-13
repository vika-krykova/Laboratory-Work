"""Практика 1: консольное приложение для поиска по архиву Common Crawl.

Этапы (по заданию):
  1. разбор аргументов CLI (argparse);
  2. поиск только по CDX-индексу (WARC на этом этапе не загружается);
  3. загрузка и разбор WARC - ТОЛЬКО при --show-text, точечно через Range;
  4. вывод таблицы через tabulate.
"""
import argparse
import io
import json
import re
import socket
import sys
import time
from collections import Counter
from urllib.parse import unquote

import requests
from bs4 import BeautifulSoup
from tabulate import tabulate

try:
    from warcio.archiveiterator import ArchiveIterator
except ImportError:
    ArchiveIterator = None

_orig_getaddrinfo = socket.getaddrinfo


def _ipv4_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    return _orig_getaddrinfo(host, port, socket.AF_INET, type, proto, flags)


socket.getaddrinfo = _ipv4_getaddrinfo

COLLINFO_URL = "https://index.commoncrawl.org/collinfo.json"
WARC_URL = "https://data.commoncrawl.org/{filename}"

FALLBACK_INDEX_URLS = [
    "https://index.commoncrawl.org/CC-MAIN-2025-05-index",
    "https://index.commoncrawl.org/CC-MAIN-2024-10-index",
    "https://index.commoncrawl.org/CC-MAIN-2023-50-index",
    "https://index.commoncrawl.org/CC-MAIN-2022-49-index",
    "https://index.commoncrawl.org/CC-MAIN-2021-49-index",
    "https://index.commoncrawl.org/CC-MAIN-2020-50-index",
]
YEARS_BACK = 6
RETRIES = 3
SKIP_PARTS = ("robots.txt", "sitemap", "/wiki/", "?C=", "&O=", ".pdf", ".xml", "?id=")
CANDIDATE_FACTOR = 3


def get_index_urls():
    try:
        resp = requests.get(COLLINFO_URL, timeout=30)
        resp.raise_for_status()
        by_year = {}
        for item in resp.json():
            year = item["id"].split("-")[2]
            by_year.setdefault(year, item["cdx-api"])
        urls = list(by_year.values())[:YEARS_BACK]
        if urls:
            return urls
    except (requests.RequestException, ValueError, KeyError, IndexError):
        pass
    print("collinfo.json недоступен, использую запасной список краулов")
    return list(FALLBACK_INDEX_URLS)


def query_index(index_url, params):
    for attempt in range(RETRIES):
        try:
            response = requests.get(index_url, params=params, timeout=30)
        except requests.RequestException as e:
            print(f"ошибка: {e}", end=" ")
        else:
            code = response.status_code
            if code == 200:
                return _parse_cdx(response.text)
            if code == 404:
                return []
            if code in (500, 502, 503, 504):
                print(f"HTTP {code}", end=" ")
            else:
                print(f"HTTP {code}")
                return None
        if attempt < RETRIES - 1:
            print("повтор...", end=" ")
            time.sleep(2 ** attempt)
    print()
    return None


def _parse_cdx(text):
    records = []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if any(part in record.get("url", "") for part in SKIP_PARTS):
            continue
        records.append(record)
    return records


def search_cdx(domain, limit, index_urls=None):
    index_urls = index_urls if index_urls is not None else get_index_urls()
    per_index = []
    failed = 0

    for index_url in index_urls:
        params = [
            ("url", f"*.{domain}/*"),
            ("output", "json"),
            ("filter", "status:200"),
            ("filter", "mime:text/html"),
            ("limit", str(limit * 3)),
        ]
        print(f"  [{index_url.rstrip('/').split('/')[-1]}]", end=" ")
        found = query_index(index_url, params)
        if found is None:
            failed += 1
            print("пропущен")
            continue
        print(f"+{len(found[:limit])}")
        per_index.append(found[:limit])

    records, seen = [], set()
    for position in range(limit):
        for found in per_index:
            if position < len(found):
                rec = found[position]
                key = (rec.get("url"), rec.get("timestamp"))
                if key not in seen:
                    seen.add(key)
                    records.append(rec)
    return records[:limit], failed


def load_warc(record):
    start = int(record["offset"])
    end = start + int(record["length"]) - 1

    response = requests.get(
        WARC_URL.format(filename=record["filename"]),
        headers={"Range": f"bytes={start}-{end}"},
        timeout=60,
    )
    response.raise_for_status()

    for entry in ArchiveIterator(io.BytesIO(response.content)):
        if entry.rec_type == "response":
            soup = BeautifulSoup(entry.content_stream().read(), "html.parser")
            for tag in soup(["script", "style", "noscript"]):
                tag.decompose()
            title = soup.title.get_text(strip=True) if soup.title else ""
            text = soup.get_text(" ", strip=True)
            return title, text[:30000]
    return "", ""


def matches(keywords, haystack):
    haystack = haystack.lower()
    return all(re.search(r"(?<!\w)" + re.escape(kw.lower()), haystack)
               for kw in keywords)


def build_table(records_by_domain, keywords, show_text, limit_per_domain):
    rows, kept = [], []

    for domain, records in records_by_domain.items():
        kept_in_domain = 0
        total = len(records)
        print(f"\n--- Домен: {domain} ---")

        for i, record in enumerate(records, 1):
            if kept_in_domain >= limit_per_domain:
                break
            url = record.get("url", "")
            title, text = "—", ""

            if show_text:
                print(f"[{i}/{total}] загрузка WARC: {url[:70]}")
                try:
                    title, text = load_warc(record)
                except Exception as e:
                    print(f"    Не удалось загрузить WARC -> {e}")
                    continue
                haystack = f"{unquote(url)} {title} {text}"
            else:
                haystack = unquote(url)

            if keywords and not matches(keywords, haystack):
                continue

            kept.append(record)
            kept_in_domain += 1
            row = [url, record.get("timestamp", ""), title]
            if show_text:
                row.append(text[:200])
            rows.append(row)

    headers = ["URL", "Дата архивации", "Заголовок страницы"]
    if show_text:
        headers.append("Фрагмент текста")
    print()
    if rows:
        print(tabulate(rows, headers=headers, tablefmt="grid"))
    print(f"\nВсего строк: {len(rows)}")
    return kept


def show_distribution(records):
    domains, years = Counter(), Counter()
    for record in records:
        url = record.get("url", "")
        if "://" in url:
            domains[url.split("/")[2]] += 1
        timestamp = record.get("timestamp", "")
        if len(timestamp) >= 4:
            years[timestamp[:4]] += 1

    print("\nРаспределение по доменам:")
    for domain, count in domains.most_common():
        print(f"  {domain}: {count}")
    print("\nРаспределение по годам:")
    for year, count in sorted(years.items()):
        print(f"  {year}: {count}")


def build_parser():
    parser = argparse.ArgumentParser(
        description="Поиск по архиву Common Crawl (CDX-индекс + точечная загрузка WARC)")
    parser.add_argument("keywords", nargs="*", default=[],
                        help="ключевые слова (должны встретиться все). "
                             "Без --show-text ищутся только в URL")
    parser.add_argument("--domain", nargs="+", default=["pstu.ru"],
                        help="домены для поиска (по умолчанию: pstu.ru)")
    parser.add_argument("--limit", type=int, default=10,
                        help="максимум результатов на каждый домен (по умолчанию 10)")
    parser.add_argument("--show-text", action="store_true",
                        help="загрузить WARC и показать заголовок и фрагмент текста "
                             "(ключевые слова тогда ищутся и в тексте страницы)")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.limit < 1:
        parser.error("--limit должен быть больше нуля")
    if args.show_text and ArchiveIterator is None:
        parser.error("для --show-text нужен пакет warcio: pip install -r requirements.txt")
    if args.keywords and not args.show_text:
        print("Внимание: без --show-text ключевые слова ищутся только в URL "
              "(WARC не загружается). Для поиска по тексту добавьте --show-text.\n")

    index_urls = get_index_urls()
    factor = CANDIDATE_FACTOR if args.keywords else 1
    records_by_domain, failed_total, queried = {}, 0, 0

    for domain in args.domain:
        print(f"Поиск по домену: {domain}")
        found, failed = search_cdx(domain, args.limit * factor, index_urls)
        records_by_domain[domain] = found
        failed_total += failed
        queried += len(index_urls)
        print(f"  кандидатов: {len(found)}, недоступных индексов: {failed}")

    if failed_total:
        print(f"\nВНИМАНИЕ: недоступно индексов: {failed_total} из {queried}. "
              "Пустой результат может быть следствием сбоя, а не отсутствием страниц.")

    kept = build_table(records_by_domain, args.keywords, args.show_text, args.limit)
    if kept:
        show_distribution(kept)
    elif failed_total < queried:
        print("Ничего не найдено. Попробуйте меньше ключевых слов или другой домен.")

    return 1 if queried and failed_total == queried else 0


if __name__ == "__main__":
    sys.exit(main())
