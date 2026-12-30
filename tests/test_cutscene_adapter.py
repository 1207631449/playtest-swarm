import unittest, json, tempfile
from pathlib import Path
from playtest_swarm.adapters.cutscene_adapter import CutsceneAdapter
from playtest_swarm.adapters.expressions import expression
from playtest_swarm.swarm import run_swarm


class CutsceneTests(unittest.TestCase):
    def test_expression(self):
        for op, expected in [
            ("+", 5),
            ("-", 1),
            ("==", False),
            ("!=", True),
            ("<", False),
            ("<=", False),
            (">", True),
            (">=", True),
            ("and", True),
            ("or", True),
        ]:
            self.assertEqual(
                expression(
                    dict(
                        op=op,
                        left=dict(type="var", name="x"),
                        right=dict(type="lit", value=2),
                    ),
                    {"x": 3},
                ),
                expected,
            )
        self.assertTrue(expression("not false and (1 + 2 == 3 or absent)", {}))
        with self.assertRaises(ValueError):
            expression("__import__('os')", {})

    def test_compiled(self):
        story = {
            "title": "A long winter",
            "version": 1,
            "start": "dock",
            "vars": {"gold": 1},
            "scenes": [
                {
                    "id": "dock",
                    "video": "intro.mp4",
                    "on_enter": [{"var": "gold", "op": "+=", "expr": {"lit": 2}}],
                    "prompt": "Board?",
                    "choices": [
                        {
                            "id": "pay",
                            "text": "Pay",
                            "target": "cross",
                            "when": {
                                "op": ">=",
                                "left": {"var": "gold"},
                                "right": {"lit": 3},
                            },
                            "set": [{"var": "gold", "op": "-=", "value": 3}],
                        },
                        {"id": "stay", "text": "Stay", "target": "winter"},
                    ],
                    "default": "stay",
                },
                {"id": "cross", "next": "spring"},
                {"id": "spring", "ending": True, "ending_title": "Spring"},
                {"id": "winter", "ending": True, "ending_title": "Winter"},
            ],
        }
        with tempfile.TemporaryDirectory(dir=".") as d:
            path = Path(d) / "story.json"
            path.write_text(json.dumps(story))
            game = CutsceneAdapter(d)
            self.assertTrue(game.reset().actions[1].default)
            s = game.snapshot()
            self.assertEqual(game.step("pay").observation.vars["gold"], 0)
            self.assertEqual(game.step("0").observation.ending_title, "Spring")
            game.restore(s)
            self.assertEqual(game.observe().vars["gold"], 3)
            self.assertEqual(game.step("stay").observation.ending_title, "Winter")
            self.assertEqual(
                run_swarm(CutsceneAdapter(path))["coverage"]["endings"], 100
            )

    def test_markdown(self):
        with tempfile.TemporaryDirectory(dir=".") as d:
            path = Path(d) / "test.md"
            path.write_text(
                """---
start: home
vars: {coin: 1}
---
# scene home
video: intro.mp4
prompt: Buy?
on_enter: coin += 1
- Buy -> shop [when coin >= 2] [set coin -= 2]
- Jump -> missing
# shop
- More -> home [when coin > 0]
"""
            )
            game = CutsceneAdapter(path)
            self.assertEqual(game.reset().vars["coin"], 2)
            self.assertFalse(game.step("0").observation.actions)
            self.assertEqual(
                {i["type"] for i in run_swarm(game)["findings"]},
                {"softlock", "runtime_crash", "dead_choice"},
            )

    def test_bad_math(self):
        g = CutsceneAdapter({"scenes": {"a": {"on_enter": "x = 2 + 'no'"}}})
        self.assertTrue(g.reset().error)
