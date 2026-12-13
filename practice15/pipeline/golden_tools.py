import csv
import sys
from collections import defaultdict
from pathlib import Path

from . import config, pages

ROOT = config.ROOT
GOLD = ROOT / "data" / "golden"
HEADER = ["doc", "page", "table_idx", "row", "col", "rowspan", "colspan", "text"]


def render_page(doc, page):
    import cv2
    cfg = config.load()
    out = GOLD / "images"
    out.mkdir(parents=True, exist_ok=True)
    img = pages.render(ROOT / "data" / "corpus" / f"{doc}.pdf", int(page), cfg["render_dpi"] // 2)
    f = out / f"{doc}_p{page}.png"
    cv2.imwrite(str(f), img)
    print(f"Сохранено: {f}")


def check():
    f = GOLD / "golden.csv"
    rows = list(csv.DictReader(open(f, encoding="utf-8")))
    errors = []
    if not rows or list(rows[0].keys()) != HEADER:
        errors.append(f"заголовок должен быть: {','.join(HEADER)}")
    by_page = defaultdict(list)
    for i, r in enumerate(rows, 2):
        try:
            for k in HEADER[1:7]:
                int(r[k])
        except (ValueError, TypeError):
            errors.append(f"строка {i}: нецелое значение в числовой колонке")
            continue
        by_page[(r["doc"], int(r["page"]))].append(r)
    for (doc, pno), rs in by_page.items():
        if not (Path(ROOT / "data" / "corpus" / f"{doc}.pdf")).exists():
            errors.append(f"{doc}: нет такого PDF в data/corpus/")
        occ = defaultdict(list)
        for r in rs:
            for rr in range(int(r["row"]), int(r["row"]) + int(r["rowspan"])):
                for cc in range(int(r["col"]), int(r["col"]) + int(r["colspan"])):
                    occ[(rr, cc)].append(r["text"])
        for pos, v in occ.items():
            if len(v) > 1:
                errors.append(f"{doc} стр.{pno}: ячейка {pos} занята дважды (проверьте rowspan/colspan)")
    pg = GOLD / "golden_pages.csv"
    listed = {(r["doc"], int(r["page"])) for r in csv.DictReader(open(pg, encoding="utf-8"))} if pg.exists() else set()
    if listed != set(by_page):
        errors.append("набор страниц в golden.csv и golden_pages.csv не совпадает")
    print(f"страниц в golden set: {len(by_page)}")
    for e in errors:
        print("ОШИБКА:", e)
    print("OK" if not errors else f"найдено ошибок: {len(errors)}")
    return 1 if errors else 0


if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[1] == "render":
        render_page(sys.argv[2], sys.argv[3])
    elif sys.argv[1:2] == ["check"]:
        sys.exit(check())
    else:
        print(__doc__)
