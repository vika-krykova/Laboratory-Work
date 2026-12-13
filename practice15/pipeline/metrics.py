import random
from .tables import flat_text, norm_text


def levenshtein(a, b):
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def cer(gold_text, pred_text):
    gold_text, pred_text = norm_text(gold_text), norm_text(pred_text)
    if not gold_text:
        return 0.0 if not pred_text else 1.0
    return levenshtein(gold_text, pred_text) / len(gold_text)


def table_cer(gold_cells, pred_cells):
    return cer(flat_text(gold_cells), flat_text(pred_cells))


class _Node:
    __slots__ = ("tag", "attrs", "text", "children")

    def __init__(self, tag, attrs=None, text="", children=None):
        self.tag, self.attrs, self.text = tag, attrs or {}, text
        self.children = children or []


def build_tree(cells):
    root = _Node("table")
    rows = {}
    for c in sorted(cells, key=lambda c: (c.row, c.col)):
        rows.setdefault(c.row, []).append(c)
    for r in sorted(rows):
        tr = _Node("tr")
        for c in rows[r]:
            tr.children.append(_Node("td", {"rs": c.rowspan, "cs": c.colspan}, norm_text(c.text)))
        root.children.append(tr)
    return root


def _rename_cost(a, b):
    if a.tag != b.tag:
        return 1.0
    if a.tag == "td":
        if a.attrs != b.attrs:
            return 1.0
        m = max(len(a.text), len(b.text))
        return levenshtein(a.text, b.text) / m if m else 0.0
    return 0.0


def _size(n):
    return 1 + sum(_size(c) for c in n.children)


def _tree_edit_distance(t1, t2):
    def prep(root):
        nodes, lml, keyroots = [], [], []

        def post(n):
            first = None
            for ch in n.children:
                l = post(ch)
                first = l if first is None else first
            nodes.append(n)
            idx = len(nodes) - 1
            lml.append(first if first is not None else idx)
            return lml[idx]

        post(root)
        seen = {}
        for i in range(len(nodes)):
            seen[lml[i]] = i
        keyroots = sorted(seen.values())
        return nodes, lml, keyroots

    n1, l1, k1 = prep(t1)
    n2, l2, k2 = prep(t2)
    td = [[0.0] * len(n2) for _ in range(len(n1))]

    for i in k1:
        for j in k2:
            m, n = i - l1[i] + 2, j - l2[j] + 2
            fd = [[0.0] * n for _ in range(m)]
            for x in range(1, m):
                fd[x][0] = fd[x - 1][0] + 1
            for y in range(1, n):
                fd[0][y] = fd[0][y - 1] + 1
            for x in range(1, m):
                for y in range(1, n):
                    ii, jj = l1[i] + x - 1, l2[j] + y - 1
                    if l1[ii] == l1[i] and l2[jj] == l2[j]:
                        fd[x][y] = min(fd[x - 1][y] + 1, fd[x][y - 1] + 1,
                                       fd[x - 1][y - 1] + _rename_cost(n1[ii], n2[jj]))
                        td[ii][jj] = fd[x][y]
                    else:
                        p, q = l1[ii] - l1[i], l2[jj] - l2[j]
                        fd[x][y] = min(fd[x - 1][y] + 1, fd[x][y - 1] + 1,
                                       fd[p][q] + td[ii][jj])
    return td[-1][-1]


def teds(gold_cells, pred_cells):
    if not gold_cells and not pred_cells:
        return 1.0
    if not gold_cells or not pred_cells:
        return 0.0
    g, p = build_tree(gold_cells), build_tree(pred_cells)
    return max(0.0, 1.0 - _tree_edit_distance(g, p) / max(_size(g), _size(p)))


def bootstrap_ci(values, n_boot=2000, seed=0, alpha=0.05):
    if not values:
        return (float("nan"), float("nan"))
    rng = random.Random(seed)
    means = sorted(sum(rng.choice(values) for _ in values) / len(values) for _ in range(n_boot))
    return means[int(alpha / 2 * n_boot)], means[int((1 - alpha / 2) * n_boot) - 1]
