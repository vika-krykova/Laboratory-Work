from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

import recsys
from pipeline import io as pio
from pipeline.monitor import task
from pipeline.schemas import EmptyResult, check_not_empty, validate_frame


def build_args(cfg: dict, staging: Path, out: Path) -> list[str]:
    rc = cfg["recommend"]
    args = ["--dataset", cfg["dataset"], "--path", str(staging), "--model", str(rc["models"]), "--evaluate",
            "--output", str(out), "--seed", str(rc["seed"]), "--min-interactions", str(rc["min_interactions"]),
            "--min-history", str(rc["min_history"]), "--n-test", str(rc["n_test"]),
            "--rel-threshold", str(rc["rel_threshold"]), "--factors", str(rc["factors"])]
    args += ["--k", *[str(k) for k in rc["k"]]]
    if rc.get("mmr"):
        args += ["--mmr", *[str(x) for x in rc["mmr"]]]
    return args


@task("train")
def train(cfg: dict, ds: str) -> dict:
    staging = pio.layer_dir(cfg, "staging", ds)
    check_not_empty(pd.read_csv(staging / "ratings.csv"), "staging/ratings.csv")
    info: dict = {}

    def run(tmp: Path):
        recsys.main(build_args(cfg, staging, tmp))
        metrics = pd.read_csv(tmp / "metrics.csv")
        if len(metrics) == 0:
            raise EmptyResult("EMPTY_INPUT: пустой результат, обучение не вернуло ни одной метрики")
        validate_frame(metrics, "metrics")
        info["run"] = json.loads((tmp / "run_log.json").read_text(encoding="utf-8"))
        info["metrics_rows"] = len(metrics)

    pio.write_partition(cfg, "results", ds, run)
    data = info["run"]["data"]
    return {"rows_in": int(data["train"]), "rows_out": int(info["metrics_rows"]),
            "extra": {"eval_users": int(data["eval_users"]), "interactions": int(data["interactions"]),
                      "split": data["split"], "fit_seconds": {m: v["fit_sec"] for m, v in info["run"]["timings"].items()}}}
