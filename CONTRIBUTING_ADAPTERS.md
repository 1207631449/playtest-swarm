# Adding an adapter

Implement `BaseGameAdapter` and register a factory before calling the CLI or registry in your process. The example below implements two states and a reversible counter.

```python
from playtest_swarm.adapters import Action, BaseGameAdapter, Observation, StepResult
from playtest_swarm.adapters.registry import register, create
from playtest_swarm.swarm import run_swarm

class Bell(BaseGameAdapter):
    supports_snapshot = True

    def __init__(self, target):
        self.limit = int(target)
        self.count = 0

    def reset(self):
        self.count = 0
        return self.observe()

    def observe(self):
        done = self.count >= self.limit
        return Observation(
            state_id="finish" if done else "door",
            text="Welcome" if done else "Ring the bell",
            actions=[] if done else [Action("ring", "Ring")],
            vars={"count": self.count},
            ending=done,
        )

    def step(self, action_id):
        if action_id != "ring" or self.observe().ending:
            raise ValueError(action_id)
        self.count += 1
        return StepResult(self.observe())

    def snapshot(self):
        return self.count

    def restore(self, snap):
        self.count = snap

    def graph_spec(self):
        return {
            "door": {"choices": {"ring": {"text": "Ring", "target": "finish"}}},
            "finish": {"choices": {}, "ending": True},
        }

register("bell", Bell)
game = create("1", "bell")
try:
    print(run_swarm(game)["coverage"])
finally:
    game.close()
```

- Observations contain only current player-visible data. Keep action IDs stable across guard changes. Store every transition-relevant variable in the state key via vars or dom_hash.
- Represent an in-game failure with Observation.error and unchanged successful interactions with StepResult.noop. Snapshot values must survive subsequent mutations and multiple restores.
- Static declarations are keyed by scene ID, with choices keyed by action ID. Include unavailable choices, their guards and targets. Verification uses actual transitions.
- Live adapters inherit supports_snapshot=False and an empty graph. Provide repro_script(ids) for a portable replay and capture(obs) for optional screenshots. Always release resources in close().
- Test reset isolation, branch restoration, terminal states and errors using unittest. Keep optional dependencies behind the factory boundary.
