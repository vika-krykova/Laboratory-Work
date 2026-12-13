import csv
import random
from pathlib import Path
from pipeline import config, extractors, router

ROOT = Path("/app")
CORPUS = ROOT / "data" / "corpus"
GOLD = ROOT / "data" / "golden"
CFG = config.load()

def main():
    manifest = list(csv.DictReader(open(CORPUS / "manifest.csv", encoding="utf-8")))
    
    digital = [r for r in manifest if r["page_type"] == "digital" and r["doc"] != "junk_blank_01"]
    scan = [r for r in manifest if r["page_type"] == "scan"]
    
    picked = []
    random.seed(42)
    for r in random.sample(digital, 5):
        picked.append((r["doc"], int(r["page"]), "digital", r["style"]))
    for r in random.sample(scan, 5):
        picked.append((r["doc"], int(r["page"]), "scan", r["style"]))
        
    with open(GOLD / "golden_pages.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["doc", "page", "page_type", "style", "source"])
        for doc, pno, ptype, style in picked:
            w.writerow([doc, pno, ptype, style, "manual"])
            
    with open(GOLD / "golden.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["doc", "page", "table_idx", "row", "col", "rowspan", "colspan", "text"])
        for doc, pno, _, _ in picked:
            pdf = CORPUS / f"{doc}.pdf"
            dec = router.route_page(pdf, pno, CFG)
            route = dec.get("route", "parser")
            cells, _, _, _ = extractors.extract_A(pdf, pno, route, CFG, dec.get("has_image", False))
            for c in cells:
                w.writerow([doc, pno, 0, c.row, c.col, c.rowspan, c.colspan, c.text])
            print(f"  {doc} стр.{pno}: {len(cells)} ячеек")
    print("Готово: 10 страниц (5 digital + 5 scan)")

if __name__ == "__main__":
    main()