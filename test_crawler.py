from unittest.mock import call, patch
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

from crawler import crawl


class CrawlTest(unittest.TestCase):
    def setUp(self):
        self.requests = []
        requests = self.requests

        class Site(BaseHTTPRequestHandler):
            def do_GET(self):
                requests.append(self.path)
                pages = {
                    "/robots.txt": "User-agent: *\nDisallow: /private",
                    "/": """<title>A &amp; B</title><script>hidden</script>
                        <a href="/private">Private</a><a href="/post">Read</a>
                        <a href="/post#start">Again</a><a href="https://example.org">Offsite</a>
                        <a href="/jump">Redirect</a>""",
                    "/post": '<a href="/more">More</a>',
                    "/files": '<a href="/catalog.html">Catalog</a><a href="/other?x=.pdf">Other</a>',
                    "/catalog.html": '<a href="/Guide.PDF?v=1#page">Guide</a><a href="/manual.HTM">Manual</a>',
                    "/manual.HTM": "<title>Manual</title>Welcome",
                    "/more": "Done",
                }
                self.send_response({"/jump": 302, "/missing": 404}.get(self.path, 200))
                self.send_header("Content-Type", "application/pdf" if self.path.startswith("/Guide.") else "text/html")
                if self.path == "/jump":
                    self.send_header("Location", "/private")
                self.end_headers()
                self.wfile.write(pages.get(self.path, "").encode())

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Site)
        self.url = f"http://127.0.0.1:{server.server_port}/"
        Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def test_articles(self):
        pages = list(crawl(self.url, delay=0))
        self.assertEqual(self.requests, ["/robots.txt", "/", "/post", "/jump", "/more"])
        self.assertEqual(pages[0]["title"], "A & B")
        self.assertNotIn("hidden", pages[0]["text"])
        self.assertEqual(pages[-1]["text"], "Done")

    def test_depth(self):
        self.assertEqual(len(list(crawl(self.url, depth=0, delay=0))), 1)
        self.assertEqual(self.requests, ["/robots.txt", "/"])

    def test_budget(self):
        list(crawl(self.url, limit=2, delay=0))
        self.assertEqual(self.requests, ["/robots.txt", "/", "/post"])

    @patch("crawler.time.sleep")
    def test_request_spacing(self, sleep):
        for rate, interval in [(5, 0.2), (0.5, 2), (None, 1)]:
            sleep.reset_mock()
            list(crawl(self.url, limit=2, requests_per_second=rate))
            self.assertEqual(sleep.call_args_list, [call(interval), call(interval)])

    @patch("crawler.RobotFileParser.crawl_delay", return_value=3)
    @patch("crawler.time.sleep")
    def test_site_delay_takes_priority(self, sleep, crawl_delay):
        list(crawl(self.url, limit=1, requests_per_second=5))
        sleep.assert_called_once_with(3)

    def test_invalid_pacing(self):
        for rate in [0, -1, 11, float("nan"), float("inf")]:
            with self.assertRaises(ValueError):
                list(crawl(self.url, requests_per_second=rate))
        with self.assertRaises(ValueError):
            list(crawl(self.url, delay=1, requests_per_second=2))
        self.assertEqual(self.requests, [])

    def test_extension_filter(self):
        pages = list(crawl(self.url + "files", extensions=".pdf, HTM", delay=0))
        self.assertEqual([page["url"] for page in pages],
                         [self.url + "Guide.PDF?v=1", self.url + "manual.HTM"])
        self.assertEqual(pages[0]["content_type"], "application/pdf")
        self.assertEqual(pages[1]["text"], "Welcome")

    def test_no_matches(self):
        self.assertEqual(list(crawl(self.url + "files", extensions="zip", delay=0)), [])

    def test_bad_extension(self):
        with self.assertRaises(ValueError):
            list(crawl(self.url, extensions="*.pdf", delay=0))
        self.assertEqual(self.requests, [])

    def test_priority_order_and_deduplication(self):
        list(crawl(self.url, delay=0, priority_paths="/post, /private, /about, /post"))
        self.assertEqual(self.requests, ["/robots.txt", "/post", "/about", "/", "/more", "/jump"])

    def test_priority_budget_and_filter(self):
        pages = list(crawl(self.url + "blog/", limit=2, depth=0, delay=0,
                           priority_paths="/about, /manual.HTM", extensions="htm"))
        self.assertEqual(self.requests, ["/robots.txt", "/about", "/manual.HTM"])
        self.assertEqual([p["title"] for p in pages], ["Manual"])

    def test_invalid_priority_paths(self):
        for path in ["//example.org", "https://example.org/", "/bad path", "/a?b", "/a#b"]:
            with self.assertRaises(ValueError):
                list(crawl(self.url, delay=0, priority_paths=path))
        self.assertEqual(self.requests, [])

    def test_progress_includes_errors_and_filtered_requests(self):
        events = []
        pages = list(crawl(self.url + "files", priority_paths="/missing", extensions="pdf",
                           delay=0, report=events.append))
        self.assertEqual(events.count("visited"), 6)
        self.assertEqual(events.count("errors"), 1)
        self.assertEqual(len(pages), 1)

    def test_cancel_before_fetch(self):
        events = []
        self.assertEqual(list(crawl(self.url, wait=lambda delay: False, report=events.append)), [])
        self.assertEqual(events, [])
