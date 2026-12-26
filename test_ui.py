import json
import unittest
from http.client import HTTPConnection
from threading import Thread
from unittest.mock import ANY, patch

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
        self.assertTrue(events[0]["id"])
        self.assertEqual(events[1:-1], [{"page": p} for p in pages])
        self.assertEqual(events[-1], {"done": True, "stopped": False})
        crawl.assert_called_once_with("https://example.org/", 10, 2, requests_per_second=0.5, extensions="pdf,html", priority_paths="/about", wait=ANY, report=ANY)

    @patch("ui.crawl")
    def test_foreign_origin_blocked(self, crawl):
        with self.submit("https://example.org") as response:
            self.assertEqual(response.status, 403)
        crawl.assert_not_called()

    @patch("ui.crawl")
    def test_stop_via_http(self, crawl):
        def delayed(*args, **kwargs):
            kwargs["wait"](60)
            return []

        crawl.side_effect = delayed
        with self.submit(self.origin) as response:
            token = json.loads(response.readline())["id"]
            client = HTTPConnection(self.client.host, self.client.port, timeout=2)
            self.addCleanup(client.close)
            client.request("POST", "/control", json.dumps(dict(id=token, action="stop")),
                           {"Origin": self.origin, "Content-Type": "application/json"})
            with client.getresponse() as ack:
                self.assertEqual(json.load(ack)["state"], "stopped")
            self.assertEqual(json.loads(response.readline()), {"done": True, "stopped": True})

    def test_unknown_run(self):
        self.client.request("POST", "/control", json.dumps(dict(id="unknown", action="stop")),
                            {"Origin": self.origin, "Content-Type": "application/json"})
        with self.client.getresponse() as response:
            self.assertEqual(response.status, 400)


class RunTest(unittest.TestCase):
    def test_pause_resume(self):
        from ui import Run
        run = Run(lambda **event: None)
        run.change("pause")
        result = []
        worker = Thread(target=lambda: result.append(run.wait(0)), daemon=True)
        worker.start()
        worker.join(0.05)
        self.assertTrue(worker.is_alive())
        run.change("resume")
        worker.join(1)
        self.assertEqual(result, [True])

    def test_interrupt_long_wait(self):
        from ui import Run
        run = Run(lambda **event: None)
        result = []
        worker = Thread(target=lambda: result.append(run.wait(3600)), daemon=True)
        worker.start()
        run.change("stop")
        worker.join(1)
        self.assertEqual(result, [False])
        self.assertEqual(run.change("resume"), "stopped")
