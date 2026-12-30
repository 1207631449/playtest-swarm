import unittest, io, threading, json, zipfile
from urllib import request, error
from playtest_swarm.studio import Studio, LIMIT


class StudioTests(unittest.TestCase):
    def setUp(self):
        self.server = Studio(0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.opener = request.build_opener(request.ProxyHandler({}))

    def call(self, path, data=None, headers=None, status=200):
        url = f"http://127.0.0.1:{self.server.server_port}" + path
        try:
            r = self.opener.open(request.Request(url, data, headers or {}), timeout=8)
        except error.HTTPError as e:
            r = e
        with r:
            self.assertEqual(r.status, status)
            self.assertEqual(r.headers["Cache-Control"], "no-store")
            self.assertIn("default-src 'none'", r.headers["Content-Security-Policy"])
            return r.read()

    def test_security(self):
        for h in ("Host", "Origin", "Referer"):
            self.call("/", headers={h: "https://evil.invalid"}, status=403)
        self.call("/report/%2e%2e/studio.py", status=403)
        self.call("/api/upload-game?filename=..%2Fa.md", b"a", status=400)
        self.call("/api/run", b"", {"Content-Length": str(LIMIT + 1)}, 413)
        z = io.BytesIO()
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("../evil.yaml", "unsafe")
        self.call("/api/upload-game?filename=a.zip", z.getvalue(), status=400)

    def test_bundle(self):
        z = io.BytesIO()
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("bundle/game.yaml", "rooms: {start: {ending: true}}")
        self.call("/api/upload-game?filename=game.zip", z.getvalue())
        self.assertEqual(
            json.loads(self.call("/api/run", b"{}"))["summary"]["health"], 100
        )

    def test_flow(self):
        for path in ["/", "/studio.js", "/studio.css", "/api/state"]:
            self.call(path)
        self.call("/api/load-demo", b"")
        r = json.loads(self.call("/api/run", b'{"llm_api_key":"private-key"}'))
        self.assertEqual(r["report_url"], "/report/")
        for path in [
            "/report/",
            "/report/report.js",
            "/api/export-html",
            "/api/export-zip",
        ]:
            self.assertTrue(self.call(path))
        for file in self.server.root.rglob("*"):
            if file.is_file():
                self.assertNotIn(b"private-key", file.read_bytes())
        self.call(
            "/api/upload-game?filename=t.json", b'{"rooms":{"a":{"ending":true}}}'
        )
        self.assertEqual(
            json.loads(self.call("/api/run", b"{}"))["summary"]["health"], 100
        )
