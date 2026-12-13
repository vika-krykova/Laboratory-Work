import io
import json
import unittest
from unittest import mock

import requests

import practice1 as p

IDX = ["https://index.commoncrawl.org/CC-MAIN-A-index",
       "https://index.commoncrawl.org/CC-MAIN-B-index"]


def resp(status=200, text=""):
    r = mock.Mock()
    r.status_code = status
    r.text = text
    return r


def cdx(*urls, ts="20240101000000"):
    return "\n".join(json.dumps({"url": u, "timestamp": ts, "offset": "0",
                                 "length": "1", "filename": "f.warc.gz"}) for u in urls)


@mock.patch("practice1.time.sleep", lambda *_: None)
class SearchCdxTests(unittest.TestCase):
    def test_index_unreachable_does_not_crash(self):
        with mock.patch("practice1.requests.get", side_effect=requests.ConnectionError("x")):
            records, failed = p.search_cdx("pstu.ru", 5, IDX)
        self.assertEqual((records, failed), ([], 2))

    def test_failed_second_index_does_not_duplicate(self):
        answers = [resp(200, cdx("https://pstu.ru/0")), requests.ConnectionError("x")]
        with mock.patch("practice1.requests.get", side_effect=answers + [requests.ConnectionError("x")] * 5):
            records, failed = p.search_cdx("pstu.ru", 5, IDX)
        self.assertEqual([r["url"] for r in records], ["https://pstu.ru/0"])
        self.assertEqual(failed, 1)

    def test_http_403_skips_body(self):
        with mock.patch("practice1.requests.get", return_value=resp(403, cdx("https://pstu.ru/1"))):
            records, failed = p.search_cdx("pstu.ru", 5, IDX)
        self.assertEqual((records, failed), ([], 2))

    def test_404_is_empty_not_failure(self):
        with mock.patch("practice1.requests.get", return_value=resp(404, "No Captures found")):
            records, failed = p.search_cdx("pstu.ru", 5, IDX)
        self.assertEqual((records, failed), ([], 0))

    def test_dedup_and_year_interleave(self):
        a = resp(200, cdx("https://pstu.ru/1", "https://pstu.ru/2", ts="20250101000000"))
        b = resp(200, cdx("https://pstu.ru/1", "https://pstu.ru/2", ts="20230101000000"))
        with mock.patch("practice1.requests.get", side_effect=[a, b]):
            records, _ = p.search_cdx("pstu.ru", 3, IDX)
        self.assertEqual(len(records), len({(r["url"], r["timestamp"]) for r in records}))
        self.assertEqual({r["timestamp"][:4] for r in records}, {"2025", "2023"})

    def test_skip_parts(self):
        text = cdx("https://pstu.ru/robots.txt", "https://pstu.ru/a.pdf", "https://pstu.ru/ok")
        with mock.patch("practice1.requests.get", return_value=resp(200, text)):
            records, _ = p.search_cdx("pstu.ru", 5, IDX[:1])
        self.assertEqual([r["url"] for r in records], ["https://pstu.ru/ok"])


class BuildTableTests(unittest.TestCase):
    rec = {"url": "https://pstu.ru/perm", "timestamp": "20240101000000"}

    def test_warc_not_loaded_without_show_text(self):
        with mock.patch("practice1.load_warc") as lw:
            kept = p.build_table({"pstu.ru": [self.rec]}, [], False, 10)
        lw.assert_not_called()
        self.assertEqual(len(kept), 1)

    def test_warc_loaded_with_show_text_and_keyword_filter(self):
        with mock.patch("practice1.load_warc", return_value=("Пермь", "текст про Пермь")) as lw:
            kept = p.build_table({"pstu.ru": [self.rec]}, ["пермь"], True, 10)
        lw.assert_called_once()
        self.assertEqual(len(kept), 1)

    def test_keyword_without_show_text_checks_url_only(self):
        with mock.patch("practice1.load_warc") as lw:
            kept = p.build_table({"pstu.ru": [self.rec]}, ["nothing"], False, 10)
        lw.assert_not_called()
        self.assertEqual(kept, [])

    def test_matches_word_start(self):
        self.assertTrue(p.matches(["итас"], "кафедра ИТАС пнипу"))
        self.assertFalse(p.matches(["итас"], "митасс"))
        self.assertFalse(p.matches(["пермь", "пастернак"], "только пермь"))


class WarcTests(unittest.TestCase):
    def test_range_header_and_parse(self):
        try:
            from warcio.warcwriter import WARCWriter
            from warcio.statusandheaders import StatusAndHeaders
        except ImportError:
            self.skipTest("warcio не установлен")
        buf = io.BytesIO()
        w = WARCWriter(buf, gzip=True)
        html = "<html><head><title>Заголовок</title></head><body>Привет мир</body></html>".encode()
        hdr = StatusAndHeaders("200 OK", [("Content-Type", "text/html")], protocol="HTTP/1.1")
        w.write_record(w.create_warc_record("http://x.ru/", "response",
                                            payload=io.BytesIO(html), http_headers=hdr))
        r = mock.Mock(content=buf.getvalue())
        rec = {"offset": "100", "length": "50", "filename": "a/b.warc.gz"}
        with mock.patch("practice1.requests.get", return_value=r) as g:
            title, text = p.load_warc(rec)
        self.assertEqual(g.call_args.kwargs["headers"], {"Range": "bytes=100-149"})
        self.assertEqual(title, "Заголовок")
        self.assertIn("Привет мир", text)


class MainTests(unittest.TestCase):
    @mock.patch("practice1.time.sleep", lambda *_: None)
    def test_exit_code_when_all_indexes_down(self):
        with mock.patch("practice1.get_index_urls", return_value=IDX), \
             mock.patch("practice1.requests.get", side_effect=requests.ConnectionError("x")):
            self.assertEqual(p.main(["--limit", "2"]), 1)

    def test_bad_limit(self):
        with self.assertRaises(SystemExit):
            p.main(["--limit", "0"])


if __name__ == "__main__":
    unittest.main()
