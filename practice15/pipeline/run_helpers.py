from .tables import to_grid


def grid_text(cells, max_rows=8):
    if not cells:
        return "(таблица не найдена)"
    g = to_grid(cells)
    lines = [" | ".join(x if x else "·" for x in row) for row in g[:max_rows]]
    if len(g) > max_rows:
        lines.append(f"... ещё {len(g) - max_rows} строк")
    return "\n".join(lines)
