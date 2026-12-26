"""Run the local WebCrawler interface."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from crawler import crawl, normalize, parse_extensions


class Interface(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/":
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(Path(__file__).with_name("index.html").read_bytes())

    def emit(self, **event):
        self.wfile.write((json.dumps(event) + "\n").encode())

    def do_POST(self):
        origin = f"http://127.0.0.1:{self.server.server_port}"
        if (self.path != "/crawl" or self.headers.get("Origin") != origin
                or self.headers.get("Content-Type") != "application/json"):
            self.send_error(403)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 16384:
                raise ValueError
            data = json.loads(self.rfile.read(size))
            url = normalize(data["url"])
            extensions = data.get("extensions", "")
            parse_extensions(extensions)
            limit, depth, rate = data["limit"], data["depth"], data["rate"]
            if (type(limit) is not int or not 1 <= limit <= 1000
                    or type(depth) is not int or not 0 <= depth <= 20
                    or type(rate) not in (int, float) or not 1/3600 <= rate <= 10):
                raise ValueError
        except (ValueError, AttributeError, KeyError, TypeError):
            self.send_error(400)
            return

        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            for page in crawl(url, limit, depth, requests_per_second=rate, extensions=extensions,
                              priority_paths=data.get("priority_paths", "")):
                self.emit(page=page)
            self.emit(done=True)
        except OSError as error:
            if not isinstance(error, (BrokenPipeError, ConnectionResetError)):
                self.emit(error=str(error))
        except Exception as error:
            self.emit(error=str(error))


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 8765), Interface) as server:
        print("Open http://127.0.0.1:8765")
        server.serve_forever()
