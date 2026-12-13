import json
import subprocess
import sys
import textwrap
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest


class FlakyHandler(BaseHTTPRequestHandler):
    calls = 0

    def do_GET(self):
        type(self).calls += 1
        n = type(self).calls
        code = 429 if n == 1 else 503 if n == 2 else 200
        self.send_response(code)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.end_headers()
        self.wfile.write(b'<html><h1>ok</h1></html>')

    def log_message(self, *args):
        pass


SCRIPT = textwrap.dedent('''
    import json, sys, scrapy
    from scrapy.crawler import CrawlerProcess

    class S(scrapy.Spider):
        name = 's'
        start_urls = [sys.argv[1]]

        def parse(self, response):
            yield {'h1': response.css('h1::text').get()}

    p = CrawlerProcess({
        'LOG_LEVEL': 'DEBUG', 
        'ROBOTSTXT_OBEY': False, 
        'DOWNLOAD_DELAY': 0,
        'RETRY_ENABLED': True, 
        'RETRY_TIMES': 3,
        'RETRY_HTTP_CODES': [500, 502, 503, 504, 429]
    })
    c = p.create_crawler(S)
    p.crawl(c)
    p.start()
    print(json.dumps(c.stats.get_stats(), default=str))
''')


def test_retry_on_429_and_503():
    FlakyHandler.calls = 0
    server = HTTPServer(('127.0.0.1', 0), FlakyHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        out = subprocess.run([sys.executable, '-c', SCRIPT, f'http://127.0.0.1:{server.server_port}/'],
                             capture_output=True, text=True, timeout=60)
    finally:
        server.shutdown()
    
    assert out.returncode == 0, out.stderr
    stats = json.loads(out.stdout.strip().splitlines()[-1])
    
    assert FlakyHandler.calls == 3, f"STDERR:\n{out.stderr}\nSTDOUT:\n{out.stdout}"
    
    assert stats.get('downloader/response_status_count/429') == 1
    assert stats.get('downloader/response_status_count/503') == 1
    assert stats.get('item_scraped_count') == 1