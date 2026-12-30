import unittest, tempfile
from playtest_swarm.demo_gen import generate, mist_manor
from playtest_swarm.adapters.registry import create
from playtest_swarm.swarm import run_swarm
from playtest_swarm.cli import main


class SwarmTests(unittest.TestCase):
    def test_gauntlet(self):
        g = create(mist_manor())
        r = run_swarm(g)
        self.assertEqual(r, run_swarm(g))
        self.assertEqual(len(r["runs"]), 15)
        self.assertIn("DNF", [x["status"] for x in r["runs"]])
        found = {(x["node"], x["type"]) for x in r["findings"]}
        for pair in [
            ("attic_door", "softlock"),
            ("secret_crypt_v2", "runtime_crash"),
            ("butler_hall", "infinite_loop"),
            ("ending_true_dawn", "unreachable_ending"),
            ("vault_dial", "dead_button"),
            ("vault_dial", "confusion_wall"),
        ]:
            self.assertIn(pair, found)
        for x in r["findings"]:
            compile(x["repro_script"], "repro", "exec")
            o = g.reset()
            for f in x["trace"]:
                self.assertEqual((f["state"], f["vars"]), (o.state_id, o.vars))
                if f["action"] is not None:
                    o = g.step(f["action"]).observation

    def test_clean(self):
        r = run_swarm(create(mist_manor(True)))
        self.assertEqual(r["findings"], [])
        self.assertEqual(r["coverage"]["endings"], 100)

    def test_cutoff(self):
        r = run_swarm(create(mist_manor()), state_limit=2)
        self.assertFalse(r["verification"]["complete"])
        self.assertFalse(
            any(x["type"].startswith("unreachable") for x in r["findings"])
        )

    def test_loop_and_dominated_choice(self):
        r = run_swarm(create({"rooms": {"a": {"next": "a"}}}))
        self.assertEqual([f["type"] for f in r["findings"]], ["infinite_loop"])
        r = run_swarm(
            create(
                {
                    "rooms": {
                        "a": {
                            "choices": [
                                {"text": "Win", "target": "b", "set": {"score": 2}},
                                {"text": "Lose", "target": "b", "set": {"score": 1}},
                            ]
                        },
                        "b": {"ending": True},
                    }
                }
            )
        )
        self.assertTrue(any("dominated" in i["detail"] for i in r["findings"]))

    def test_cli_fail(self):
        with tempfile.TemporaryDirectory(dir=".") as d:
            self.assertEqual(
                main(["run", str(generate(d)), "-o", d, "--fail-on", "p0"]), 1
            )
