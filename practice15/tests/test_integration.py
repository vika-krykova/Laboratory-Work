import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline import config, contract, corpus, extractors, router  
from pipeline.tables import n_cols 

CFG = config.load()


def make_pdf(path, style, bad_total=False):
    rng = random.Random(7)
    matrix, spans = corpus._table_data(rng, style, 1234, bad_total)
    spec = {"order_id": 1234, "supplier": "Test", "style": style, "matrix": matrix, "spans": spans}
    Path(path).write_bytes(corpus._digital_pdf_bytes(spec))
    return corpus._gold_cells(matrix, spans)


class DigitalPageTests(unittest.TestCase):
    def test_digital_ruled_goes_to_parser_and_passes_contract(self):
        with tempfile.TemporaryDirectory() as d:
            pdf = Path(d) / "x.pdf"
            make_pdf(pdf, "merged")
            dec = router.route_page(pdf, 1, CFG)
            self.assertEqual(dec["route"], "parser")
            cells, model, conf, _ = extractors.extract_A(pdf, 1, "parser", CFG, False)
            self.assertEqual(n_cols(cells), 4)
            self.assertEqual(contract.validate(cells, "invoice", CFG)[0], [])

    def test_bad_total_is_quarantined(self):
        with tempfile.TemporaryDirectory() as d:
            pdf = Path(d) / "x.pdf"
            make_pdf(pdf, "ruled", bad_total=True)
            cells, *_ = extractors.extract_A(pdf, 1, "parser", CFG, False)
            self.assertIn("total_mismatch", contract.validate(cells, "invoice", CFG)[0])


if __name__ == "__main__":
    unittest.main()
