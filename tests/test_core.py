import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline import config, contract, metrics, router  
from pipeline.tables import Cell, cells_from_boxes, n_cols, to_grid 

CFG = config.load()


def inv(rows, header=("Item", "Qty", "Price", "Amount"), total=None, merged_total=False):
    cells = [Cell(0, i, 1, 1, h) for i, h in enumerate(header)]
    r = 1
    for row in rows:
        cells += [Cell(r, i, 1, 1, v) for i, v in enumerate(row)]
        r += 1
    if merged_total:
        cells += [Cell(r, 0, 1, 3, "Total"), Cell(r, 3, 1, 1, total)]
    else:
        cells += [Cell(r, 0, 1, 1, "Total"), Cell(r, 1, 1, 1, ""), Cell(r, 2, 1, 1, ""), Cell(r, 3, 1, 1, total)]
    return cells


class ContractTests(unittest.TestCase):
    rows = [["Pipe", "2", "3.50", "7.00"], ["Valve", "1", "10.00", "10.00"]]

    def test_ok(self):
        self.assertEqual(contract.validate(inv(self.rows, total="17.00"), "invoice", CFG)[0], [])

    def test_ok_with_merged_total(self):
        self.assertEqual(contract.validate(inv(self.rows, total="17.00", merged_total=True), "invoice", CFG)[0], [])

    def test_total_mismatch(self):
        self.assertIn("total_mismatch", contract.validate(inv(self.rows, total="27.00"), "invoice", CFG)[0])

    def test_non_numeric(self):
        rows = [["Pipe", "2", "3.5O", "7.00"]]
        reasons = contract.validate(inv(rows, total="7.00"), "invoice", CFG)[0]
        self.assertTrue(any(r.startswith("non_numeric_cell") for r in reasons))

    def test_line_total(self):
        rows = [["Pipe", "2", "3.50", "8.00"]]
        reasons = contract.validate(inv(rows, total="8.00"), "invoice", CFG)[0]
        self.assertTrue(any(r.startswith("line_total_mismatch") for r in reasons))

    def test_col_count(self):
        cells = [Cell(0, i, 1, 1, "x") for i in range(3)]
        self.assertTrue(contract.validate(cells, "invoice", CFG)[0][0].startswith("col_count_mismatch"))

    def test_no_table_and_generic(self):
        self.assertEqual(contract.validate([], "invoice", CFG)[0], ["no_table"])
        self.assertEqual(contract.validate([Cell(0, 0, 1, 1, "a")], "generic", CFG)[0], ["table_too_small"])

    def test_section_row_is_skipped(self):
        rows = [["Pipe", "2", "3.50", "7.00"], ["Hardware", "", "", ""]]
        self.assertEqual(contract.validate(inv(rows, total="7.00"), "invoice", CFG)[0], [])


class MetricsTests(unittest.TestCase):
    def test_cer(self):
        self.assertEqual(metrics.cer("abcd", "abcd"), 0.0)
        self.assertAlmostEqual(metrics.cer("abcd", "abxd"), 0.25)
        self.assertEqual(metrics.cer("", ""), 0.0)

    def test_teds_identity_and_span_penalty(self):
        g = [Cell(0, 0, 1, 2, "Order"), Cell(1, 0, 1, 1, "a"), Cell(1, 1, 1, 1, "b")]
        self.assertEqual(metrics.teds(g, g), 1.0)
        split = [Cell(0, 0, 1, 1, "Order"), Cell(0, 1, 1, 1, ""), Cell(1, 0, 1, 1, "a"), Cell(1, 1, 1, 1, "b")]
        self.assertLess(metrics.teds(g, split), 1.0)
        self.assertEqual(metrics.teds(g, []), 0.0)

    def test_teds_text_sensitivity(self):
        a = [Cell(0, 0, 1, 1, "hello"), Cell(0, 1, 1, 1, "world")]
        b = [Cell(0, 0, 1, 1, "hallo"), Cell(0, 1, 1, 1, "world")]
        self.assertTrue(0.8 < metrics.teds(a, b) < 1.0)


class TablesTests(unittest.TestCase):
    def test_boxes_to_spans(self):
        boxes = [(0, 0, 100, 10, "T", 1), (0, 10, 50, 20, "a", 1), (50, 10, 100, 20, "b", 1)]
        cells = cells_from_boxes(boxes)
        self.assertEqual((cells[0].colspan, n_cols(cells)), (2, 2))
        self.assertEqual(to_grid(cells)[1], ["a", "b"])


class RouterTests(unittest.TestCase):
    def test_token_f1(self):
        self.assertEqual(router.token_f1("a b c", "c b a"), 1.0)
        self.assertLess(router.token_f1("alpha beta", "gamma delta"), 0.1)


if __name__ == "__main__":
    unittest.main()
