from dataclasses import dataclass, asdict
import re


@dataclass
class Cell:
    row: int
    col: int
    rowspan: int = 1
    colspan: int = 1
    text: str = ""
    conf: float = 1.0

    def to_dict(self):
        return asdict(self)


def norm_text(s):
    return re.sub(r"\s+", " ", (s or "")).strip()


def cells_from_boxes(boxes, tol=2.0):
    if not boxes:
        return []

    def uniq(vals):
        vals = sorted(vals)
        out = [vals[0]]
        for v in vals[1:]:
            if v - out[-1] > tol:
                out.append(v)
        return out

    xs = uniq([b[0] for b in boxes] + [b[2] for b in boxes])
    ys = uniq([b[1] for b in boxes] + [b[3] for b in boxes])

    def idx(edges, v):
        return min(range(len(edges)), key=lambda i: abs(edges[i] - v))

    cells = []
    for x0, y0, x1, y1, text, conf in boxes:
        c0, c1 = idx(xs, x0), idx(xs, x1)
        r0, r1 = idx(ys, y0), idx(ys, y1)
        if c1 <= c0 or r1 <= r0:
            continue
        cells.append(Cell(r0, c0, r1 - r0, c1 - c0, norm_text(text), float(conf)))
    cells.sort(key=lambda c: (c.row, c.col))
    return cells


def to_grid(cells):
    if not cells:
        return []
    n_r = max(c.row + c.rowspan for c in cells)
    n_c = max(c.col + c.colspan for c in cells)
    grid = [[""] * n_c for _ in range(n_r)]
    for c in cells:
        grid[c.row][c.col] = c.text
    return grid


def n_cols(cells):
    return max((c.col + c.colspan for c in cells), default=0)


def n_rows(cells):
    return max((c.row + c.rowspan for c in cells), default=0)


def flat_text(cells):
    return " ".join(c.text for c in sorted(cells, key=lambda c: (c.row, c.col)) if c.text)
