from __future__ import annotations

import hashlib
import io as stdio
import json
import time
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from pipeline import io as pio
from pipeline.monitor import log_event, task, utcnow
from pipeline.schemas import EmptyResult, SchemaError, TransientError

REQUIRED = ["ratings.csv", "movies.csv"]
OPTIONAL = ["tags.csv"]


def generate_movielens(n_users: int = 120, n_movies: int = 150, seed: int = 0) -> dict[str, bytes]:
    rng = np.random.default_rng(seed)
    genres = ["Action", "Comedy", "Drama", "Sci-Fi", "Romance", "Horror"]
    movie_genre = rng.integers(0, len(genres), n_movies)
    user_genre = rng.integers(0, len(genres), n_users)
    popularity = rng.zipf(1.5, n_movies).clip(max=30).astype(float)
    rows = []
    for u in range(n_users):
        n = int(rng.integers(20, 50))
        w = popularity * np.where(movie_genre == user_genre[u], 5, 1)
        for t, m in enumerate(rng.choice(n_movies, n, replace=False, p=w / w.sum())):
            r = float(np.clip(np.round((3 + 1.5 * (movie_genre[m] == user_genre[u]) + rng.normal(0, 0.8)) * 2) / 2, 0.5, 5))
            rows.append((u + 1, m + 1, r, 1_500_000_000 + u * 1000 + t))
    ratings = pd.DataFrame(rows, columns=["userId", "movieId", "rating", "timestamp"])
    movies = pd.DataFrame({
        "movieId": np.arange(1, n_movies + 1),
        "title": [f"Movie {i} ({1980 + i % 40})" for i in range(n_movies)],
        "genres": [genres[g] + ("|" + genres[(g + 1) % 6] if i % 3 == 0 else "") for i, g in enumerate(movie_genre)]})
    tags = pd.DataFrame({"userId": rng.integers(1, n_users + 1, 200), "movieId": rng.integers(1, n_movies + 1, 200),
                         "tag": rng.choice(["funny", "dark", "classic", "twist"], 200), "timestamp": 1_500_000_000})
    return {"ratings.csv": ratings.to_csv(index=False).encode(), "movies.csv": movies.to_csv(index=False).encode(),
            "tags.csv": tags.to_csv(index=False).encode()}


def download(url: str, timeout: float, attempts: int, base_delay: float) -> bytes:
    last = None
    for i in range(1, attempts + 1):
        delay = base_delay * 2 ** (i - 1)
        try:
            r = requests.get(url, timeout=timeout, headers={"User-Agent": "practice9-pipeline/1.0"})
            if r.status_code == 429 or r.status_code >= 500:
                delay = float(r.headers.get("Retry-After", delay))
                raise requests.HTTPError(f"HTTP {r.status_code}")
            if r.status_code >= 400:
                raise SchemaError(f"источник вернул HTTP {r.status_code} для {url}: адрес или формат изменился")
            return r.content
        except (requests.Timeout, requests.ConnectionError, requests.HTTPError) as e:
            last = e
            log_event("download_retry", level="warning", status="retry", attempt=i, of=attempts, error=repr(e), sleep_s=delay if i < attempts else 0)
            if i < attempts:
                time.sleep(delay)
    raise TransientError(f"не удалось скачать {url} за {attempts} попыток: {last!r}")


def fetch_zip(cfg: dict) -> dict[str, bytes]:
    src = cfg["source"]
    cache = pio.layer_dir(cfg, "cache") / Path(src["url"]).name
    if cache.exists() and zipfile.is_zipfile(cache):
        log_event("cache_hit", path=str(cache))
        data = cache.read_bytes()
    else:
        data = download(src["url"], src["timeout_s"], src["attempts"], src["backoff_s"])
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(data)
    try:
        zf = zipfile.ZipFile(stdio.BytesIO(data))
    except zipfile.BadZipFile as e:
        cache.unlink(missing_ok=True)
        raise SchemaError(f"скачанный файл не является zip-архивом: {e}")
    out = {}
    for member in zf.namelist():
        base = Path(member).name
        if base in REQUIRED + OPTIONAL:
            out[base] = zf.read(member)
    return out


def fetch_local(cfg: dict) -> dict[str, bytes]:
    d = Path(cfg["source"]["local_dir"])
    d = d if d.is_absolute() else pio.ROOT / d
    return {n: (d / n).read_bytes() for n in REQUIRED + OPTIONAL if (d / n).exists()}


@task("collect")
def collect(cfg: dict, ds: str) -> dict:
    mode = cfg["source"]["mode"]
    if mode == "download":
        files = fetch_zip(cfg)
    elif mode == "synthetic":
        files = generate_movielens(**cfg["source"].get("synthetic", {}))
    else:
        files = fetch_local(cfg)
    absent = [n for n in REQUIRED if n not in files]
    if absent:
        raise SchemaError(f"в источнике нет обязательных файлов {absent}; найдено {sorted(files)}")

    manifest = {"ds": ds, "collected_at": utcnow(), "mode": mode, "files": {}}
    for name, blob in files.items():
        rows = max(blob.count(b"\n") - 1, 0) if blob.strip() else 0
        manifest["files"][name] = {"rows": rows, "bytes": len(blob), "sha256": hashlib.sha256(blob).hexdigest()}
    n = manifest["files"]["ratings.csv"]["rows"]
    if n == 0:
        raise EmptyResult("EMPTY_INPUT: пустой результат, в ratings.csv нет ни одной оценки")

    def write(tmp: Path):
        for name, blob in files.items():
            (tmp / name).write_bytes(blob)
        (tmp / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    pio.write_partition(cfg, "raw", ds, write)
    return {"rows_in": n, "rows_out": n, "extra": {"files": sorted(files), "mode": mode}}