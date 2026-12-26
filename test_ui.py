import json
import unittest
from http.client import HTTPConnection
from threading import Thread
from unittest.mock import patch

from ui import Interface, ThreadingHTTPServer


class InterfaceTest(unittest.TestCase):
    def setUp(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Interface)
        Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.client = HTTPConnection(*server.server_address, timeout=3)
        self.addCleanup(self.client.close)
        self.origin = f"http://127.0.0.1:{server.server_port}"

    def submit(self, origin):
        data = dict(url="https://example.org/", limit=10, depth=2, rate=0.5, extensions="pdf,html", priority_paths="/about")
        self.client.request("POST", "/crawl", json.dumps(data),
                            {"Origin": origin, "Content-Type": "application/json"})
        return self.client.getresponse()

    @patch("ui.crawl")
    def test_page_stream(self, crawl):
        pages = [dict(url=f"https://example.org/{i}", title="Title", text="Text")
                 for i in range(3)]
        crawl.return_value = pages
        with self.submit(self.origin) as response:
            events = [json.loads(line) for line in response]
        self.assertEqual(events, [{"page": p} for p in pages] + [{"done": True}])
        crawl.assert_called_once_with("https://example.org/", 10, 2, requests_per_second=0.5, extensions="pdf,html", priority_paths="/about")

    @patch("ui.crawl")
    def test_foreign_origin_blocked(self, crawl):
        with self.submit("https://example.org") as response:
            self.assertEqual(response.status, 403)
        crawl.assert_not_called()
