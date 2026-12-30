import unittest, tempfile, json
from pathlib import Path
from playtest_swarm.adapters.narrative_adapter import NarrativeAdapter


class NarrativeTests(unittest.TestCase):
    def file(self, name, data):
        temp = tempfile.TemporaryDirectory(dir=".")
        self.addCleanup(temp.cleanup)
        file = Path(temp.name) / name
        file.write_text(data, encoding="utf8")
        return NarrativeAdapter(file)

    def test_yaml(self):
        game = self.file(
            "a.yaml", "rooms:\n  h:\n    choices:\n    - {text: Wait, dead_noop: true}"
        )
        game.reset()
        self.assertTrue(game.step("0").noop)

    def test_graph(self):
        g = self.file(
            "story.json",
            json.dumps(
                {
                    "nodes": [{"id": "x"}, {"id": "y", "terminal": True}],
                    "edges": [{"from": "x", "to": "y", "label": "Go"}],
                }
            ),
        )
        self.assertEqual(g.reset().actions[0].text, "Go")
        self.assertTrue(g.step("0").observation.ending)

    def test_twine(self):
        g = self.file(
            "test.html",
            """<tw-storydata startnode="2"><tw-passagedata pid="1" name="Out">Fin</tw-passagedata>
        <tw-passagedata pid="2" name="Home">&lt;&lt;set $key = 1&gt;&gt;&lt;&lt;if $key gt 0&gt;&gt;[[open->Out]]&lt;&lt;/if&gt;&gt;
        (set: $a to 2)(if: $a is 1)[[[Never]]] [[Left&lt;-Out]] [[Next|Out]] [[Out]]</tw-passagedata></tw-storydata>""",
        )
        self.assertEqual(
            [a.text for a in g.reset().actions], ["open", "Left", "Next", "Out"]
        )
        self.assertTrue(g.step("2").observation.ending)

    def test_ink(self):
        g = self.file(
            "t.ink.json",
            json.dumps(
                {
                    "inkVersion": 21,
                    "root": [
                        [{"->": "gate"}, "done"],
                        "done",
                        {
                            "gate": ["^Hello", "^Enter", {"*": "inside"}],
                            "inside": ["^Done", "end"],
                        },
                    ],
                }
            ),
        )
        g.reset()
        self.assertEqual(g.step("0").observation.actions[0].text, "Enter")
        self.assertTrue(g.step("0").observation.ending)
