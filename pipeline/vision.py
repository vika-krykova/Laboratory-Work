import cv2
import numpy as np
import pytesseract
from pytesseract import Output

from .tables import cells_from_boxes, norm_text


def deskew(gray, max_angle=5.0, step=0.25):
    small = cv2.resize(gray, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
    bw = (small < 160).astype(np.uint8)
    h, w = bw.shape
    best, best_angle = -1.0, 0.0
    for a in np.arange(-max_angle, max_angle + 1e-9, step):
        m = cv2.getRotationMatrix2D((w / 2, h / 2), float(a), 1.0)
        rot = cv2.warpAffine(bw, m, (w, h), flags=cv2.INTER_NEAREST)
        score = float(np.var(rot.sum(axis=1)))
        if score > best:
            best, best_angle = score, float(a)
    if abs(best_angle) < 1e-6:
        return gray, 0.0
    h, w = gray.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), best_angle, 1.0)
    out = cv2.warpAffine(gray, m, (w, h), flags=cv2.INTER_CUBIC, borderValue=255)
    return out, best_angle


def _clusters(profile, thr, gap=6):
    idx = np.where(profile > thr)[0]
    out, start, prev = [], None, None
    for i in idx:
        if start is None:
            start = prev = i
        elif i - prev <= gap:
            prev = i
        else:
            out.append((start + prev) / 2.0)
            start = prev = i
    if start is not None:
        out.append((start + prev) / 2.0)
    return out


def detect_grid(gray):
    bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 25, 15)
    h, w = bw.shape
    hmask = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (w // 25, 1)))
    vmask = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, h // 40)))
    ys = _clusters(hmask.sum(axis=1) / 255.0, 0.35 * w * 0.5)
    xs = _clusters(vmask.sum(axis=0) / 255.0, 0.35 * h * 0.12)
    if len(ys) < 2 or len(xs) < 2:
        return []

    def covered(mask, x0, y0, x1, y1, vertical):
        reg = mask[max(y0, 0):y1, max(x0, 0):x1]
        if reg.size == 0:
            return False
        return (reg.max(axis=1 if vertical else 0) > 0).mean() > 0.6

    R, C = len(ys) - 1, len(xs) - 1
    parent = list(range(R * C))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        parent[find(a)] = find(b)

    for r in range(R):
        for c in range(C):
            if c + 1 < C: 
                x = int(xs[c + 1])
                if not covered(vmask, x - 3, int(ys[r]) + 4, x + 4, int(ys[r + 1]) - 3, True):
                    union(r * C + c, r * C + c + 1)
            if r + 1 < R:   
                y = int(ys[r + 1])
                if not covered(hmask, int(xs[c]) + 4, y - 3, int(xs[c + 1]) - 3, y + 4, False):
                    union(r * C + c, (r + 1) * C + c)
    groups = {}
    for r in range(R):
        for c in range(C):
            groups.setdefault(find(r * C + c), []).append((r, c))
    boxes = []
    for members in groups.values():
        rs = [m[0] for m in members]
        cs = [m[1] for m in members]
        boxes.append((xs[min(cs)], ys[min(rs)], xs[max(cs) + 1], ys[max(rs) + 1]))
    return boxes


MIN_WORD_CONF = 30.0 


def ocr_region(gray, box, lang, pad=6):
    x0, y0, x1, y1 = [int(v) for v in box]
    crop = gray[y0 + pad:y1 - pad, x0 + pad:x1 - pad]
    if crop.size == 0:
        return "", 0.0
    crop = cv2.copyMakeBorder(crop, 10, 10, 10, 10, cv2.BORDER_CONSTANT, value=255)
    d = pytesseract.image_to_data(crop, lang=lang, config="--oem 3 --psm 6", output_type=Output.DICT)
    words = [(t, float(c)) for t, c in zip(d["text"], d["conf"]) if t.strip() and float(c) >= MIN_WORD_CONF]
    if not words:
        return "", 0.0
    return norm_text(" ".join(t for t, _ in words)), sum(c for _, c in words) / len(words) / 100.0


def remove_lines(gray):
    bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 25, 15)
    h, w = bw.shape
    hm = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (w // 25, 1)))
    vm = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, h // 40)))
    mask = cv2.dilate(cv2.bitwise_or(hm, vm), np.ones((3, 3), np.uint8))
    out = gray.copy()
    out[mask > 0] = 255
    return out


def ocr_words(gray, lang, psm=6):
    gray = remove_lines(gray)
    d = pytesseract.image_to_data(gray, lang=lang, config=f"--oem 3 --psm {psm}", output_type=Output.DICT)
    words = []
    for i, t in enumerate(d["text"]):
        if t.strip() and float(d["conf"][i]) >= 0:
            words.append({"text": t.strip(), "x0": d["left"][i], "y0": d["top"][i],
                          "x1": d["left"][i] + d["width"][i], "y1": d["top"][i] + d["height"][i],
                          "conf": float(d["conf"][i])})
    return words


def words_to_cells(words, gap_factor=2.5):
    if not words:
        return []
    med_h = float(np.median([w["y1"] - w["y0"] for w in words]))
    words = sorted(words, key=lambda w: (w["y0"] + w["y1"]) / 2)
    rows, cur = [], [words[0]]
    for w in words[1:]:
        yc = (w["y0"] + w["y1"]) / 2
        if abs(yc - np.mean([(v["y0"] + v["y1"]) / 2 for v in cur])) <= 0.6 * med_h:
            cur.append(w)
        else:
            rows.append(cur)
            cur = [w]
    rows.append(cur)
    ivs = sorted((w["x0"], w["x1"]) for w in words)
    bands = [list(ivs[0])]
    for a, b in ivs[1:]:
        if a - bands[-1][1] > gap_factor * med_h:
            bands.append([a, b])
        else:
            bands[-1][1] = max(bands[-1][1], b)
    boxes = []
    for r, row in enumerate(rows):
        buckets = {}
        for w in sorted(row, key=lambda w: w["x0"]):
            xc = (w["x0"] + w["x1"]) / 2
            ci = min(range(len(bands)), key=lambda i: 0 if bands[i][0] <= xc <= bands[i][1]
                     else min(abs(xc - bands[i][0]), abs(xc - bands[i][1])))
            buckets.setdefault(ci, []).append(w)
        if len(buckets) < 2:   
            continue
        for ci in range(len(bands)):
            ws = buckets.get(ci, [])
            text = " ".join(w["text"] for w in ws)
            conf = sum(w["conf"] for w in ws) / len(ws) / 100.0 if ws else 1.0
            boxes.append((ci, r, ci + 1, r + 1, text, conf))
    used = sorted({b[1] for b in boxes})
    remap = {r: i for i, r in enumerate(used)}
    boxes = [(c0, remap[r0], c1, remap[r0] + 1, t, cf) for c0, r0, c1, _, t, cf in boxes]
    return cells_from_boxes(boxes, tol=0.1)