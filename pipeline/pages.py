import hashlib
import re
from pathlib import Path

import numpy as np
import pdfplumber
import pypdfium2 as pdfium


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def page_key(doc_sha, page):
    return hashlib.sha256(f"{doc_sha}:{page}".encode()).hexdigest()[:16]


def n_pages(path):
    with pdfplumber.open(path) as pdf:
        return len(pdf.pages)


def render(path, page_no, dpi=300):
    pdf = pdfium.PdfDocument(str(path))
    img = pdf[page_no - 1].render(scale=dpi / 72).to_pil().convert("L")
    return np.asarray(img)


def diagnose(plumber_page):
    text = plumber_page.extract_text() or ""
    chars = len(text.strip())
    nonspace = [ch for ch in text if not ch.isspace()]
    alnum = sum(ch.isalnum() for ch in nonspace)
    page_area = float(plumber_page.width * plumber_page.height) or 1.0
    img_area = 0.0
    for im in plumber_page.images:
        w = max(0.0, min(im["x1"], plumber_page.width) - max(im["x0"], 0))
        h = max(0.0, min(im["bottom"], plumber_page.height) - max(im["top"], 0))
        img_area += w * h
    bad = text.count("\ufffd") + len(re.findall(r"\(cid:\d+\)|cid:\d+", text))
    return {
        "chars": chars,
        "alnum_share": round(alnum / max(len(nonspace), 1), 3),
        "image_ratio": round(min(img_area / page_area, 1.0), 3),
        "bad_markers": bad,
        "n_vector_edges": len(plumber_page.edges),
    }
