import re

from .tables import n_cols, to_grid

INT_RE = re.compile(r"^-?\d+$")
DEC_RE = re.compile(r"^-?\d+(\.\d{1,2})?$")


def parse_number(text):
    t = (text or "").replace(" ", "").replace(",", ".")
    return float(t) if DEC_RE.match(t) else None


def _is_total_marker(text, marker):
    first = (text or "").strip().lower()
    if not first:
        return False
    return first == marker or first.startswith(marker + ":") or first.startswith(marker + ".")


def validate(cells, profile_name, cfg):
    if not cells:
        return ["no_table"], None
    prof = cfg["contract"]["profiles"].get(profile_name) or {}
    grid = to_grid(cells)
    if not prof:   
        reasons = []
        if len(grid) < 2 or n_cols(cells) < 2:
            reasons.append("table_too_small")
        return reasons, None

    cols = prof["columns"]
    reasons = []
    if n_cols(cells) != len(cols):
        return [f"col_count_mismatch(expected {len(cols)}, got {n_cols(cells)})"], None

    header = next((i for i, row in enumerate(grid)
                   if [x.strip().lower() for x in row] == [c.lower() for c in cols]), None)
    if header is None:
        return ["header_not_found"], None

    marker = prof["total_marker"]
    total_row = next((i for i in range(header + 1, len(grid))
                      if _is_total_marker(next((x for x in grid[i] if x.strip()), ""), marker)), None)
    if total_row is None:
        return ["total_row_not_found"], header

    tol = cfg["contract"]["money_tolerance"]
    types = prof["types"]
    bad_cells, line_bad, amounts = 0, 0, []
    for row in grid[header + 1:total_row]:
        if sum(1 for x in row if x.strip()) <= 1: 
            continue
        rec = dict(zip(cols, row))
        parsed = {}
        for col, typ in types.items():
            v = rec[col].strip()
            ok = bool(INT_RE.match(v)) if typ == "int" else bool(DEC_RE.match(v.replace(",", ".")))
            if not ok:
                bad_cells += 1
            else:
                parsed[col] = float(v.replace(",", "."))
        if "amount" in parsed:
            amounts.append(parsed["amount"])
        if {"qty", "price", "amount"} <= parsed.keys() and abs(parsed["qty"] * parsed["price"] - parsed["amount"]) > tol:
            line_bad += 1
    if bad_cells:
        reasons.append(f"non_numeric_cell(x{bad_cells})")
    if line_bad:
        reasons.append(f"line_total_mismatch(x{line_bad})")
    total_txt = next((x for x in reversed(grid[total_row]) if x.strip()), "")
    total = parse_number(total_txt)
    if total is None:
        reasons.append("total_not_numeric")
    elif not bad_cells and abs(sum(amounts) - total) > tol:
        reasons.append("total_mismatch")
    return reasons, header