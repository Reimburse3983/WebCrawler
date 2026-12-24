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
                    "/more": "Done",
                }
                self.send_response(302 if self.path == "/jump" else 200)
                self.send_header("Content-Type", "text/html")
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
