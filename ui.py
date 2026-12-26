"""Run the local WebCrawler interface."""
import json
import secrets
import time
from threading import Condition, Lock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from crawler import crawl, normalize, parse_extensions


runs = {}
registry_lock = Lock()


class Run:
    def __init__(self, emit):
        self.emit = emit
        self.condition = Condition()
        self.state = "running"
        self.totals = {"visited": 0, "errors": 0}

    def change(self, action):
        with self.condition:
            if self.state != "stopped":
                self.state = {"pause": "paused", "resume": "running", "stop": "stopped"}[action]
                self.condition.notify_all()
            return self.state

    def wait(self, delay):
        deadline = time.monotonic() + delay
        while True:
            with self.condition:
                if self.state == "stopped":
                    return False
                remaining = deadline - time.monotonic()
                if self.state == "running" and remaining <= 0:
                    return True
                timeout = 5 if self.state == "paused" else min(5, remaining)
                notified = self.condition.wait(timeout)
            # Check that the streaming client is still connected during long waits.
            if not notified and timeout == 5:
                self.emit(heartbeat=True)

    def report(self, key):
        self.totals[key] += 1
        self.emit(stats=self.totals)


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
        if (self.path not in ("/crawl", "/control") or self.headers.get("Origin") != origin
                or self.headers.get("Content-Type") != "application/json"):
            self.send_error(403)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 16384:
                raise ValueError
            data = json.loads(self.rfile.read(size))
            if self.path == "/control":
                with registry_lock:
                    run = runs.get(data["id"])
                if not run or data["action"] not in ("pause", "resume", "stop"):
                    raise ValueError
                state = run.change(data["action"])
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.emit(state=state)
                return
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
        token = secrets.token_urlsafe()
        run = Run(self.emit)
        with registry_lock:
            runs[token] = run
        try:
            self.emit(id=token)
            for page in crawl(url, limit, depth, requests_per_second=rate, extensions=extensions,
                              priority_paths=data.get("priority_paths", ""),
                              wait=run.wait, report=run.report):
                self.emit(page=page)
            self.emit(done=True, stopped=run.state == "stopped")
        except OSError as error:
            if not isinstance(error, (BrokenPipeError, ConnectionResetError)):
                self.emit(error=str(error))
        except Exception as error:
            self.emit(error=str(error))
        finally:
            with registry_lock:
                runs.pop(token, None)


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 8765), Interface) as server:
        print("Open http://127.0.0.1:8765")
        server.serve_forever()
