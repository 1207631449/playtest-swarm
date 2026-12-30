import unittest, tempfile, zipfile
from pathlib import Path
from playtest_swarm.cli import main
from playtest_swarm.report import render
from playtest_swarm.adapters.registry import create
from playtest_swarm.swarm import run_swarm


class ReportTests(unittest.TestCase):
    def test_assets(self):
        for js in Path("src/playtest_swarm").rglob("*.js"):
            self.assertNotRegex(
                js.read_text(encoding="utf8"),
                "innerHTML|outerHTML|insertAdjacentHTML|eval",
            )

    def test_escaping_and_media(self):
        with tempfile.TemporaryDirectory(dir=".") as d:
            out = Path(d)
            (out / "media").mkdir()
            (out / "media/shot-0001.png").write_bytes(b"image")
            r = run_swarm(
                create({"rooms": {"start": {"prompt": "</script>&", "ending": True}}})
            )
            r["nodes"][0]["screenshot"] = "media/shot-0001.png"
            render(r, out, single_file=True, zip=True)
            text = (out / "playtest-report.html").read_text(encoding="utf8")
            self.assertIn(r"\u003c/script\u003e\u0026", text)
            self.assertIn("data:image/png;base64,aW1hZ2U=", text)
            with zipfile.ZipFile(out / "playtest-report.zip") as z:
                self.assertIn(".nojekyll", z.namelist())
                self.assertIn("media/shot-0001.png", z.namelist())

    def test_demo_and_run(self):
        with tempfile.TemporaryDirectory(dir=".") as d:
            self.assertEqual(main(["demo", "-o", d, "--single-file", "--zip"]), 0)
            self.assertEqual(
                main(
                    [
                        "run",
                        str(Path(d) / "mist_manor/game.yaml"),
                        "-o",
                        d,
                        "--lang",
                        "en",
                        "--theme",
                        "editorial",
                        "--llm-api-key",
                        "private-key",
                        "--single-file",
                        "--zip",
                    ]
                ),
                0,
            )
            for file in Path(d).rglob("*"):
                if file.is_file():
                    self.assertNotIn(b"private-key", file.read_bytes())
            with zipfile.ZipFile(Path(d) / "playtest-report.zip") as z:
                for name in z.namelist():
                    self.assertNotIn(b"private-key", z.read(name))
