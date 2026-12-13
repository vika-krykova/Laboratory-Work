import re

import pdfplumber

from . import vision
from .pages import diagnose, render


def _tokens(text):
    return re.findall(r"[a-zа-я0-9]+", (text or "").lower())


def token_f1(a, b):
    from collections import Counter
    ca, cb = Counter(_tokens(a)), Counter(_tokens(b))
    inter = sum((ca & cb).values())
    if not ca and not cb:
        return 1.0
    return 2 * inter / max(sum(ca.values()) + sum(cb.values()), 1)


def layer_vs_ocr_similarity(path, page_no, plumber_page, cfg):
    gray, _ = vision.deskew(render(path, page_no, cfg["render_dpi"]))
    words = vision.ocr_words(gray, cfg["ocr_lang"], psm=6)
    ocr_text = " ".join(w["text"] for w in words)
    return token_f1(plumber_page.extract_text() or "", ocr_text)


def route_page(path, page_no, cfg):
    r = cfg["router"]
    with pdfplumber.open(path) as pdf:
        page = pdf.pages[page_no - 1]
        f = diagnose(page)
        sane = (f["chars"] >= r["min_chars"] and f["alnum_share"] >= r["min_alnum_share"]
                and f["bad_markers"] <= r["max_bad_markers"])
        sim = None
        if not sane:
            route = "ocr"
            if f["chars"] < r["min_chars"]:
                reason = f"нет текстового слоя ({f['chars']} симв.)"
            elif f["bad_markers"] > r["max_bad_markers"]:
                reason = f"битый слой: маркеров {f['bad_markers']}"
            else:
                reason = f"слой не осмыслен: доля букв/цифр {f['alnum_share']}"
        elif f["image_ratio"] >= r["hybrid_image_ratio"]:
            sim = layer_vs_ocr_similarity(path, page_no, page, cfg)
            if sim >= r["layer_ocr_min_sim"]:
                route = "parser"
                reason = f"гибрид: слой {f['chars']} симв. подтверждён OCR (sim={sim:.2f})"
            else:
                route = "ocr"
                reason = f"гибрид: слой расходится с OCR (sim={sim:.2f}) - слою не верим"
        else:
            route = "parser"
            reason = f"текстовый слой: {f['chars']} симв., доля букв/цифр {f['alnum_share']}"
    return {**f, "layer_ocr_sim": None if sim is None else round(sim, 3),
            "route": route, "reason": reason, "has_image": f["image_ratio"] > 0.05}
