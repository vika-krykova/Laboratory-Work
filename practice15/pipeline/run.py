import argparse
import csv
import hashlib
import json
import shutil
import sys
import time
from collections import defaultdict
from pathlib import Path

import pandas as pd
import pytesseract

from . import PIPELINE_VERSION, config, contract, extractors, metrics, pages, report, router, vision
from .tables import Cell

ROOT = config.ROOT


def paths(base=None):
    base = Path(base) if base else ROOT
    return {"corpus": base / "data" / "corpus", "golden": base / "data" / "golden",
            "work": base / "work", "out": base / "outputs"}


def cfg_fingerprint(cfg):
    blob = json.dumps(cfg, sort_keys=True) + PIPELINE_VERSION + str(pytesseract.get_tesseract_version())
    return hashlib.sha256(blob.encode()).hexdigest()[:8]


def write_table(df, path, allow_csv_fallback=False):
    path = Path(path)
    try:
        df.to_parquet(path, index=False)
    except ImportError as e:
        if not allow_csv_fallback:
            raise RuntimeError("нужен pyarrow: pip install -r requirements.txt") from e
        print(f"  [dev] pyarrow нет, пишу CSV вместо {path.name}")
        df.to_csv(path.with_suffix(".csv"), index=False)


def read_manifest(corpus_dir):
    m = {}
    f = Path(corpus_dir) / "manifest.csv"
    if f.exists():
        for r in csv.DictReader(open(f, encoding="utf-8")):
            m[(r["doc"], int(r["page"]))] = r
    return m


def list_pages(corpus_dir):
    out = []
    for pdf in sorted(Path(corpus_dir).glob("*.pdf")):
        for p in range(1, pages.n_pages(pdf) + 1):
            out.append((pdf, p))
    return out


def stage_router(cfg, P, manifest, tag):
    cache = P["work"] / tag / "router"
    cache.mkdir(parents=True, exist_ok=True)
    rows = []
    sha = {}
    for pdf, pno in list_pages(P["corpus"]):
        sha.setdefault(pdf, pages.file_sha256(pdf))
        key = pages.page_key(sha[pdf], pno)
        f = cache / f"{key}.json"
        if f.exists():
            rec = json.loads(f.read_text(encoding="utf-8"))
        else:
            t = time.time()
            rec = router.route_page(pdf, pno, cfg)
            rec["final_route"] = rec["route"]
            rec["probe_words"], rec["probe_conf"] = None, None
            if rec["route"] == "ocr":    
                gray, _ = vision.deskew(pages.render(pdf, pno, cfg["render_dpi"]))
                words = vision.ocr_words(gray, cfg["ocr_lang"], psm=6)
                rec["probe_words"] = len(words)
                rec["probe_conf"] = round(sum(w["conf"] for w in words) / len(words) / 100.0, 3) if words else 0.0
                r = cfg["router"]
                if rec["probe_words"] < r["unrecognized_min_words"] or rec["probe_conf"] < r["unrecognized_min_conf"]:
                    rec["final_route"] = "unrecognized"
                    rec["reason"] += f"; OCR-проба: слов {rec['probe_words']}, conf {rec['probe_conf']} - не распознано"
            rec["route_seconds"] = round(time.time() - t, 2)
            f.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        m = manifest.get((pdf.stem, pno), {})
        rows.append({"doc": pdf.stem, "doc_sha256": sha[pdf], "page": pno, "page_key": key,
                     "page_type": m.get("page_type", ""), "style": m.get("style", ""),
                     "profile": m.get("profile") or "generic",
                     "origin": m.get("origin", ""),
                     "expected_quarantine": m.get("expected_quarantine", ""), **rec})
    return rows


def stage_extract(cfg, P, route_rows, cand, tag):
    cache = P["work"] / tag / "staging" / cand
    cache.mkdir(parents=True, exist_ok=True)
    fn = extractors.EXTRACTORS[cand]
    out = {}
    for r in route_rows:
        f = cache / f"{r['page_key']}.json"
        if f.exists():
            out[r["page_key"]] = json.loads(f.read_text(encoding="utf-8"))
            continue
        if r["final_route"] == "unrecognized":
            rec = {"cells": [], "model": "none", "confidence": 0.0, "conf_source": "none", "seconds": 0.0}
        else:
            t = time.time()
            cells, model, conf, conf_src = fn(P["corpus"] / f"{r['doc']}.pdf", r["page"], r["final_route"],
                                              cfg, bool(r["has_image"]))
            if conf is None:
                conf = extractors.mean_conf(cells)
            rec = {"cells": [c.to_dict() for c in cells], "model": model, "confidence": round(conf, 4),
                   "conf_source": conf_src, "seconds": round(time.time() - t, 2)}
        f.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        out[r["page_key"]] = rec
    return out


def to_cells(rec):
    return [Cell(**c) for c in rec["cells"]]


SCHEMA = ["doc_id", "doc_sha256", "page", "page_key", "table_idx", "row", "col", "rowspan", "colspan",
          "text", "value_num", "is_header", "route", "route_reason", "candidate", "model", "model_version",
          "confidence", "confidence_source", "needs_review", "contract_status", "contract_reasons",
          "pipeline_version"]


def stage_contract(cfg, route_rows, staged, cand, versions):
    ok_rows, q_rows, verdicts = [], [], []
    thr = cfg["contract"]["review_conf_threshold"]
    for r in route_rows:
        rec = staged[r["page_key"]]
        cells = to_cells(rec)
        if r["final_route"] == "unrecognized":
            reasons, header = ["unrecognized_page"], None
        else:
            reasons, header = contract.validate(cells, r["profile"], cfg)
        status = "ok" if not reasons else "quarantine"
        needs_review = bool(cells) and rec["confidence"] < thr
        verdicts.append({"candidate": cand, "doc": r["doc"], "page": r["page"], "page_key": r["page_key"],
                         "status": status, "reasons": ";".join(reasons),
                         "expected_quarantine": r["expected_quarantine"]})
        base = {"doc_id": r["doc"], "doc_sha256": r["doc_sha256"], "page": r["page"], "page_key": r["page_key"],
                "table_idx": 0, "route": r["final_route"], "route_reason": r["reason"], "candidate": cand,
                "model": rec["model"], "model_version": versions[cand], "confidence": rec["confidence"],
                "confidence_source": rec["conf_source"], "needs_review": needs_review,
                "contract_status": status, "contract_reasons": ";".join(reasons),
                "pipeline_version": PIPELINE_VERSION}
        target = ok_rows if status == "ok" else q_rows
        if not cells:
            target.append({**base, "row": -1, "col": -1, "rowspan": 0, "colspan": 0, "text": "",
                           "value_num": None, "is_header": False})
            continue
        for c in cells:
            target.append({**base, "row": c.row, "col": c.col, "rowspan": c.rowspan, "colspan": c.colspan,
                           "text": c.text, "value_num": contract.parse_number(c.text),
                           "is_header": header is not None and c.row == header})
    mk = lambda rows: pd.DataFrame(rows, columns=SCHEMA).astype(
        {"page": "int64", "table_idx": "int64", "row": "int64", "col": "int64", "rowspan": "int64",
         "colspan": "int64", "confidence": "float64", "needs_review": "bool", "is_header": "bool",
         "value_num": "float64"})
    return mk(ok_rows), mk(q_rows), verdicts


def load_golden(golden_dir):
    gold = defaultdict(list)
    f = Path(golden_dir) / "golden.csv"
    for r in csv.DictReader(open(f, encoding="utf-8")):
        gold[(r["doc"], int(r["page"]))].append(
            Cell(int(r["row"]), int(r["col"]), int(r["rowspan"]), int(r["colspan"]), r["text"]))
    meta = {(r["doc"], int(r["page"])): r for r in csv.DictReader(open(Path(golden_dir) / "golden_pages.csv", encoding="utf-8"))}
    return gold, meta


def stage_metrics(route_rows, staged_by_cand, gold, meta):
    by_key = {(r["doc"], r["page"]): r for r in route_rows}
    rows = []
    for cand, staged in staged_by_cand.items():
        for (doc, pno), g in sorted(gold.items()):
            r = by_key[(doc, pno)]
            pred = to_cells(staged[r["page_key"]])
            rows.append({"candidate": cand, "doc": doc, "page": pno, "page_type": meta[(doc, pno)]["page_type"],
                         "style": meta[(doc, pno)]["style"], "route": r["final_route"], "n_gold": len(g),
                         "n_pred": len(pred), "teds": round(metrics.teds(g, pred), 4),
                         "cer": round(metrics.table_cer(g, pred), 4)})
    return pd.DataFrame(rows)


def choose(metrics_df, cfg):
    summ = metrics_df.groupby("candidate").agg(teds=("teds", "mean"), cer=("cer", "mean"))
    best = sorted(summ.index, key=lambda c: (-round(summ.loc[c, "teds"], 4), round(summ.loc[c, "cer"], 4), c))[0]
    return best, summ


def canonical_hash(df):
    d = df.sort_values(["doc_id", "page", "table_idx", "row", "col"]).reset_index(drop=True)
    return hashlib.sha256(d.to_csv(index=False).encode()).hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m pipeline")
    ap.add_argument("--base", help="корень проекта (по умолчанию - каталог репозитория)")
    ap.add_argument("--lang", help="переопределить ocr_lang из configs/pipeline.yaml")
    ap.add_argument("--fresh", action="store_true", help="сбросить кэш work/")
    ap.add_argument("--dev-csv-fallback", action="store_true", help="(только разработка) CSV, если нет pyarrow")
    args = ap.parse_args(argv)

    cfg = config.load()
    if args.lang:
        cfg["ocr_lang"] = args.lang
    P = paths(args.base)
    if args.fresh and P["work"].exists():
        shutil.rmtree(P["work"])
    P["out"].mkdir(parents=True, exist_ok=True)
    (P["out"] / "candidates").mkdir(exist_ok=True)

    if not (P["corpus"] / "manifest.csv").exists():
        raise FileNotFoundError("Файл data/corpus/manifest.csv не найден! Запуск остановлен. Убедитесь, что корпус на месте.")
    manifest = read_manifest(P["corpus"])
    tag = cfg_fingerprint(cfg)
    versions = extractors.model_versions(cfg["ocr_lang"])
    t0 = time.time()

    print("[1/5] роутер ...")
    route_rows = stage_router(cfg, P, manifest, tag)
    rl = pd.DataFrame(route_rows)[["doc", "page", "page_type", "style", "chars", "alnum_share", "image_ratio",
                                   "bad_markers", "layer_ocr_sim", "probe_words", "probe_conf", "route",
                                   "final_route", "reason", "page_key", "origin"]]
    rl.to_csv(P["out"] / "router_log.csv", index=False)

    staged_by_cand, tables, quars, verdicts = {}, {}, {}, []
    for cand in extractors.CANDIDATES:
        print(f"[2/5] извлечение: {cand} ...")
        staged_by_cand[cand] = stage_extract(cfg, P, route_rows, cand, tag)
        ok_df, q_df, v = stage_contract(cfg, route_rows, staged_by_cand[cand], cand, versions)
        tables[cand], quars[cand] = ok_df, q_df
        verdicts += v
        cdir = P["out"] / "candidates" / cand
        cdir.mkdir(exist_ok=True)
        write_table(ok_df, cdir / "tables.parquet", args.dev_csv_fallback)
        write_table(q_df, cdir / "quarantine.parquet", args.dev_csv_fallback)

    print("[3/5] метрики на golden set ...")
    gold, meta = load_golden(P["golden"])
    mdf = stage_metrics(route_rows, staged_by_cand, gold, meta)
    mdf.to_csv(P["out"] / "metrics_pages.csv", index=False)
    best, summ = choose(mdf, cfg)
    pd.DataFrame(verdicts).to_csv(P["out"] / "contract_verdicts.csv", index=False)

    print(f"[4/5] выбран кандидат: {best}")
    write_table(tables[best], P["out"] / "tables.parquet", args.dev_csv_fallback)
    write_table(quars[best], P["out"] / "quarantine.parquet", args.dev_csv_fallback)
    (P["out"] / "selection.json").write_text(json.dumps(
        {"selected": best, "rule": f"max mean {cfg['selection']['primary_metric']}, tie-break min {cfg['selection']['tie_break']}",
         "mean_teds": summ["teds"].round(4).to_dict(), "mean_cer": summ["cer"].round(4).to_dict()},
        ensure_ascii=False, indent=2), encoding="utf-8")

    timings = defaultdict(list)
    for cand, staged in staged_by_cand.items():
        for r in route_rows:
            timings[(cand, r["final_route"])].append(staged[r["page_key"]]["seconds"])
    pd.DataFrame([{"candidate": c, "route": rt, "pages": len(v), "mean_seconds": round(sum(v) / len(v), 3)}
                  for (c, rt), v in sorted(timings.items())]).to_csv(P["out"] / "timings.csv", index=False)

    print("[5/5] отчёт ...")
    report.build(P["out"] / "report.md", cfg, rl, mdf, best, summ, tables, quars, pd.DataFrame(verdicts),
                 gold, meta, staged_by_cand, route_rows, versions)

    checks = {"router_log.csv": hashlib.sha256((P["out"] / "router_log.csv").read_bytes()).hexdigest(),
              "metrics_pages.csv": hashlib.sha256((P["out"] / "metrics_pages.csv").read_bytes()).hexdigest(),
              "tables(canonical)": canonical_hash(tables[best]),
              "quarantine(canonical)": canonical_hash(quars[best])}
    (P["out"] / "CHECKSUMS.txt").write_text("".join(f"{v}  {k}\n" for k, v in checks.items()), encoding="utf-8")
    print(f"Готово за {time.time() - t0:.0f} с. Результаты: {P['out']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())