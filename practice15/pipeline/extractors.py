import pdfplumber
import pytesseract

from . import vision
from .pages import render
from .tables import cells_from_boxes

CANDIDATES = {
    "A_lines": "pdfplumber(lines) + OpenCV-сетка + Tesseract по ячейкам",
    "B_text": "pdfplumber(text) + Tesseract по странице + кластеризация слов",
}


def model_versions(lang):
    return {
        "A_lines": f"pdfplumber={pdfplumber.__version__}; opencv-grid; tesseract={pytesseract.get_tesseract_version()}; lang={lang}",
        "B_text": f"pdfplumber={pdfplumber.__version__}; tesseract={pytesseract.get_tesseract_version()}; lang={lang}",
    }


def _largest(tables):
    return max(tables, key=lambda t: len(t.cells)) if tables else None


def _plumber_cells(page, table):
    boxes = []
    for (x0, top, x1, bottom) in table.cells:
        text = page.crop((x0, top, x1, bottom), strict=False).extract_text() or ""
        boxes.append((x0, top, x1, bottom, text, 1.0))
    return cells_from_boxes(boxes, tol=1.5)


def _fill_from_layer(page, grid_boxes_px, dpi):
    k = 72.0 / dpi
    words = page.extract_words()
    boxes = []
    for x0, y0, x1, y1 in grid_boxes_px:
        inside = [w for w in words
                  if x0 * k <= (w["x0"] + w["x1"]) / 2 <= x1 * k and y0 * k <= (w["top"] + w["bottom"]) / 2 <= y1 * k]
        inside.sort(key=lambda w: (round(w["top"]), w["x0"]))
        boxes.append((x0, y0, x1, y1, " ".join(w["text"] for w in inside), 1.0))
    return cells_from_boxes(boxes, tol=4)


def extract_A(path, page_no, route, cfg, has_image):
    dpi, lang = cfg["render_dpi"], cfg["ocr_lang"]
    
    if route == "parser":
        with pdfplumber.open(path) as pdf:
            page = pdf.pages[page_no - 1]
            t = _largest(page.find_tables({"vertical_strategy": "lines", "horizontal_strategy": "lines"}))
            if t is not None:
                return _plumber_cells(page, t), "pdfplumber-lines", 1.0, "text_layer"
            
            if has_image:
                gray, _ = vision.deskew(render(path, page_no, dpi))
                boxes = vision.detect_grid(gray)
                if boxes:
                    return _fill_from_layer(page, boxes, dpi), "opencv-grid+text_layer", 1.0, "text_layer"
            
            t_text = _largest(page.find_tables({"vertical_strategy": "text", "horizontal_strategy": "text"}))
            if t_text is not None:
                return _plumber_cells(page, t_text), "pdfplumber-text-fallback", 1.0, "text_layer"
                
        return [], "pdfplumber-lines", 0.0, "none"
        
    gray, _ = vision.deskew(render(path, page_no, dpi))
    boxes = vision.detect_grid(gray)
    if not boxes:
        return [], "opencv-grid+tesseract", 0.0, "none"
    out = []
    for x0, y0, x1, y1 in boxes:
        text, conf = vision.ocr_region(gray, (x0, y0, x1, y1), lang)
        out.append((x0, y0, x1, y1, text, conf))
    return cells_from_boxes(out, tol=4), "opencv-grid+tesseract", None, "tesseract_word_conf"


def extract_B(path, page_no, route, cfg, has_image):
    dpi, lang = cfg["render_dpi"], cfg["ocr_lang"]
    
    if route == "parser":
        with pdfplumber.open(path) as pdf:
            page = pdf.pages[page_no - 1]
            t = _largest(page.find_tables({"vertical_strategy": "text", "horizontal_strategy": "text"}))
            if t is not None:
                return _plumber_cells(page, t), "pdfplumber-text", 1.0, "text_layer"
        return [], "pdfplumber-text", 0.0, "none"
        
    gray, _ = vision.deskew(render(path, page_no, dpi))
    words = vision.ocr_words(gray, lang, psm=6)
    cells = vision.words_to_cells(words)
    return cells, "tesseract-words", None, "tesseract_word_conf"


EXTRACTORS = {"A_lines": extract_A, "B_text": extract_B}


def mean_conf(cells):
    vals = [c.conf for c in cells if c.text]
    return sum(vals) / len(vals) if vals else 0.0