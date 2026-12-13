import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline.collect import generate_movielens


@pytest.fixture
def env(tmp_path, monkeypatch):
    src = tmp_path / "src"
    src.mkdir()
    for name, blob in generate_movielens(60, 90, 0).items():
        (src / name).write_bytes(blob)
    monkeypatch.setenv("DB_URL", f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("CFG__paths__data_dir", str(tmp_path / "data"))
    monkeypatch.setenv("CFG__paths__reports_dir", str(tmp_path / "reports"))
    monkeypatch.setenv("CFG__source__mode", "local")
    monkeypatch.setenv("CFG__source__local_dir", str(src))
    monkeypatch.setenv("CFG__validation__min_rows", "100")
    monkeypatch.setenv("CFG__recommend__factors", "8")
    monkeypatch.setenv("CFG__recommend__models", "popular,content,svd,als")
    return tmp_path
