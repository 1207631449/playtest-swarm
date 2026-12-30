import unittest, tempfile, importlib.util, sys
from pathlib import Path
from unittest.mock import patch
from urllib import request, error
from playtest_swarm.adapters.browser_adapter import BrowserAdapter, serve_game, replay
from playtest_swarm.demo_gen import generate
from playtest_swarm.cli import main


class BrowserTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=".")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.game = generate(self.root).parent

    def test_local(self):
        s = serve_game(self.game)
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        opener = request.build_opener(request.ProxyHandler({}))
        url = f"http://127.0.0.1:{s.server_port}/"
        with opener.open(url) as r:
            self.assertIn(b"MIST MANOR", r.read())
        for p in ["%2e%2e/a", "%5cfoo", "a%3Ab"]:
            with self.assertRaises(error.HTTPError):
                opener.open(url + p)

    def test_optional(self):
        with patch.dict(sys.modules, {"playwright.sync_api": None}):
            with self.assertRaisesRegex(RuntimeError, "browser"):
                BrowserAdapter(self.game)
        compile(replay("https://example.org/", ["0", "2"]), "repro", "exec")
        compile(replay(None, ["0", "2"]), "repro", "exec")

    @unittest.skipUnless(importlib.util.find_spec("playwright"), "Playwright optional")
    def test_live(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            if not Path(p.chromium.executable_path).exists():
                self.skipTest("Chromium missing")
        g = BrowserAdapter(self.game, self.root / "media")
        self.addCleanup(g.close)
        self.assertEqual(g.reset().state_id, "foyer")
        g.step("3")
        crash = g.step("0").observation
        self.assertIn("secret_crypt_v2", crash.error)
        self.assertTrue((self.root / crash.screenshot).is_file())
        g.reset()
        g.step("4")
        self.assertTrue(g.step("3").noop)
        g.reset()
        self.assertFalse(g.step("5").observation.actions)
        (self.game / "index.html").write_text(
            """<button id="start" onclick="document.querySelector('#options').hidden=false">Start</button><p id="chapter">Scene</p><div id="options" hidden><button>Go</button></div><script>window.__cutsceneDebug={state:{vars:{x:2}}}</script>"""
        )
        o = g.reset()
        self.assertEqual((o.vars, o.actions[0].text), ({"x": 2}, "Go"))
        main(["demo", "-o", str(self.root), "--single-file"])
        page = g.page
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto((self.root / "playtest-report.html").resolve().as_uri())
        page.get_by_text("中文 / EN").click()
        page.get_by_text("Friction", exact=True).click()
        page.locator(".map g").first.click()
        page.get_by_text("Next →").click()
        self.assertFalse(errors)
