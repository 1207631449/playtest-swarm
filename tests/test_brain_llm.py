import unittest, json
from unittest.mock import patch
from playtest_swarm.adapters.registry import create
from playtest_swarm.swarm import run_swarm


class BrainTests(unittest.TestCase):
    def ask(self, provider):
        game = create(
            {
                "rooms": {
                    "home": {
                        "prompt": "X" * 20000,
                        "choices": [{"text": "Door", "target": "SECRET_FUTURE"}],
                    },
                    "SECRET_FUTURE": {"ending": True},
                }
            }
        )
        return run_swarm(
            game, ["speedrunner"], 1, llm_api_key="private-key", llm_provider=provider
        )

    @patch("urllib.request.urlopen")
    def test_both(self, mock):
        choice = dict(
            action_index=0,
            inner_thought="go",
            confusion=1,
            frustration=2,
            issue_note="",
        )
        for provider in ["openai", "gemini"]:
            raw = json.dumps(choice)
            result = {
                "choices": [{"message": {"content": raw}}],
                "candidates": [{"content": {"parts": [{"text": raw}]}}],
            }
            mock.return_value.__enter__.return_value.read.return_value = json.dumps(
                result
            ).encode()
            r = self.ask(provider)
            self.assertEqual(r["runs"][0]["steps"][0]["inner_thought"], "go")
            body = mock.call_args.args[0].data
            self.assertNotIn(b"SECRET_FUTURE", body)
            self.assertLess(len(body), 4000)
            self.assertNotIn("private-key", json.dumps(r))

    @patch("urllib.request.urlopen")
    def test_malformed(self, mock):
        mock.return_value.__enter__.return_value.read.return_value = (
            b'{"choices":[{"message":{"content":"not JSON private-key"}}]}'
        )
        r = self.ask("openai")
        self.assertTrue(r["warnings"])
        self.assertNotIn("private-key", json.dumps(r))

    @patch("urllib.request.urlopen")
    def test_failure(self, mock):
        mock.side_effect = TimeoutError("private-key")
        r = self.ask("openai")
        self.assertTrue(r["warnings"])
        self.assertNotIn("private-key", json.dumps(r))
        self.assertEqual(r["runs"][0]["status"], "END")
