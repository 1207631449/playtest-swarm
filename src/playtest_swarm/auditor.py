"""Deterministic evidence collection and finite-state verification."""

from collections import Counter, defaultdict, deque

SEVERITY = dict(
    softlock="P0",
    runtime_crash="P0",
    infinite_loop="P1",
    unreachable_ending="P1",
    unreachable_node="P1",
    dead_button="P2",
    confusion_wall="P2",
    dead_choice="P3",
)


def dominates(other, current):
    if other.key() == current.key():
        return True
    if not (current.ending and other.ending and other.state_id == current.state_id):
        return False

    # Compare explicit score only. Other stats may have unknown utility.
    def rest(o):
        return {k: v for k, v in o.vars.items() if k != "score"}

    a, b = other.vars.get("score"), current.vars.get("score")
    return (
        type(a) in (int, float)
        and type(b) in (int, float)
        and a > b
        and rest(other) == rest(current)
    )


def frame(o, a=None, d=None):
    return dict(
        state=o.state_id,
        vars=o.vars,
        action=a.id if a else None,
        label=a.text if a else "",
        text=o.text,
        ending=o.ending,
        error=o.error,
        screenshot=o.screenshot,
        **(d or {}),
    )


def proof_script(name):
    return f"""import sys
from playtest_swarm.adapters.registry import create
from playtest_swarm.swarm import run_swarm
game = create(sys.argv[1])
try:
    report = run_swarm(game)
    print(report['verification'])
    print([i['detail'] for i in report['findings'] if i['node'] == {name!r}])
finally:
    game.close()
"""


def replay_script(trace):
    ids = [f["action"] for f in trace if f["action"] is not None]
    return (
        """import sys
from playtest_swarm.adapters.registry import create
game = create(sys.argv[1])
try:
    print(game.reset())
    for action in """
        + repr(ids)
        + """:
        print(game.step(action).observation)
finally:
    game.close()
"""
    )


class Auditor:
    def __init__(self, game):
        self.game = game
        self.graph = game.graph_spec()
        self.nodes = {}
        self.issues = {}
        self.edges = Counter()
        self.samples = {}

        self.complete = False
        self.states = 0
        for name, s in self.graph.items():
            node = self.node(name)
            node.update(
                ending=bool(s.get("ending")),
                title=s.get("ending_title") or s.get("prompt") or name,
            )
            for k, c in s["choices"].items():
                node["choices"][k] = dict(text=c["text"], target=c["target"], count=0)
                self.edges[name, c["target"]] += 0

    def node(self, name):
        return self.nodes.setdefault(
            name,
            dict(
                id=name,
                title=name,
                ending=False,
                visits=0,
                decisions=0,
                personas=Counter(),
                confusion=0,
                frustration=0,
                quits=0,
                bugs=[],
                choices={},
                screenshot="",
                verified=False,
            ),
        )

    def visit(self, o, who, d=None):
        n = self.node(o.state_id)
        n["visits"] += 1
        n["personas"][who] += 1
        n["ending"] |= o.ending
        if o.ending_title:
            n["title"] = o.ending_title
        if o.screenshot:
            n["screenshot"] = o.screenshot
        for a in o.actions:
            n["choices"].setdefault(a.id, dict(text=a.text, target="", count=0))
        if d:
            n["decisions"] += 1
            for k in ("confusion", "frustration"):
                n[k] += d[k]

    def add(self, kind, name, trace, detail="", aid=""):
        key = kind, name, aid
        if key in self.issues and len(self.issues[key]["trace"]) <= len(trace):
            return
        script = getattr(self.game, "repro_script", None)
        ids = [x["action"] for x in trace if x["action"] is not None]
        self.issues[key] = dict(
            type=kind,
            node=name,
            severity=SEVERITY[kind],
            detail=detail,
            trace=trace[:],
            repro_script=(
                script(ids)
                if script
                else replay_script(trace) if trace else proof_script(name)
            ),
        )

    def terminal(self, o, trace):
        if o.error:
            self.add("runtime_crash", o.state_id, trace, o.error)
        elif not o.ending and not o.actions:
            self.add("softlock", o.state_id, trace, "0 valid actions · 无可用选项")

    def verify(self, limit):
        """BFS stores predecessors, never a copy of every root-to-node path."""
        game = self.game
        start = game.reset()
        parents = {start.key(): None}
        pending = deque([(start, game.snapshot())])
        samples = {}
        possible = set()
        substitutes = {}
        changed = set()
        links = defaultdict(list)
        truncated = False

        def path(key):
            result = []
            while parents[key]:
                key, f = parents[key]
                result.append(f)
            return result[::-1]

        while pending:
            o, snap = pending.popleft()
            key = o.key()
            name = o.state_id
            if o.error or not o.actions:
                self.terminal(o, path(key) + [frame(o)])
            if name not in self.graph:
                continue
            self.node(name)["verified"] = True
            samples.setdefault(name, (key, o))
            outcomes = []
            for a in o.actions:
                game.restore(snap)
                result = game.step(a.id)
                to = result.observation
                k = to.key()
                pair = name, a.id
                possible.add(pair)
                if not to.error and not result.noop:
                    # Require the same alternative to dominate in every enabling state.
                    outcomes.append((a.id, to))
                if not result.noop:
                    changed.add(pair)
                elif (
                    not self.graph[name]["choices"][a.id].get("auto")
                    and game.step(a.id).noop
                ):
                    self.add(
                        "dead_button",
                        name,
                        path(key) + [frame(o, a), frame(to, a), frame(to)],
                        a.text,
                        a.id,
                    )
                links[key].append((k, frame(o, a)))
                if to.error:
                    self.terminal(to, path(key) + [frame(o, a), frame(to)])
                    continue
                if k not in parents:
                    if len(parents) >= limit:
                        truncated = True
                        continue
                    parents[k] = (key, frame(o, a))
                    pending.append((to, game.snapshot()))
            for i, (aid, to) in enumerate(outcomes):
                pair = name, aid
                better = {
                    other
                    for j, (other, dest) in enumerate(outcomes)
                    if (j < i or to.key() != dest.key()) and dominates(dest, to)
                }
                substitutes.setdefault(pair, better).intersection_update(better)
        self.states = len(parents)
        self.complete = not truncated
        if truncated:
            return
        # Strip states with an escape to a terminal or failure before tracing cycles.
        reverse = defaultdict(set)
        for key, arcs in links.items():
            for dest, _ in arcs:
                reverse[dest].add(key)
        safe = set(reverse).difference(links)
        stack = list(safe)
        while stack:
            for source in reverse[stack.pop()]:
                if source not in safe:
                    safe.add(source)
                    stack.append(source)
        done = set()
        for start_key in links:
            seen = {}
            trail = []
            key = start_key
            while key not in safe and key not in done and key not in seen:
                seen[key] = len(trail)
                key, f = next(
                    (arc for arc in links[key] if arc[0] != key), links[key][0]
                )
                trail.append(f)
            if key in seen and (
                len(trail) - seen[key] > 1
                or any(c.get("auto") for c in self.graph[key[0]]["choices"].values())
            ):
                cycle = trail[seen[key] :]
                self.add(
                    "infinite_loop",
                    key[0],
                    path(key) + cycle + [frame_from_cycle(cycle[0])],
                    " → ".join(f["state"] for f in cycle + [cycle[0]]),
                )
            done.update(seen)
        for name, s in self.graph.items():
            if name not in samples:
                if not self.node(name)["visits"]:
                    self.add(
                        "unreachable_ending" if s.get("ending") else "unreachable_node",
                        name,
                        [],
                        f"BFS · {self.states} states exhausted",
                    )
                continue
            key, o = samples[name]
            for aid, c in s["choices"].items():
                pair = name, aid
                if c.get("auto"):
                    continue
                if pair not in changed:
                    reason = (
                        "Guard never enabled · " + str(c.get("when"))
                        if pair not in possible
                        else "No state change"
                    )
                    self.add(
                        "dead_choice",
                        name,
                        path(key) + [frame(o)],
                        c["text"] + " · " + reason,
                        aid,
                    )
                elif substitutes.get(pair):
                    other = sorted(substitutes[pair])[0]
                    self.add(
                        "dead_choice",
                        name,
                        path(key) + [frame(o)],
                        c["text"]
                        + " · Equivalent or dominated by "
                        + s["choices"][other]["text"],
                        aid,
                    )
                elif not self.node(name)["choices"][aid]["count"]:
                    self.add(
                        "dead_choice",
                        name,
                        path(key) + [frame(o)],
                        c["text"] + " · Untested by players",
                        aid,
                    )

    def finish(self, runs, warnings):
        for name, n in self.nodes.items():
            for k in ("confusion", "frustration"):
                n[k] = round(n[k] / max(1, n["decisions"]), 1)
            if max(n["confusion"], n["frustration"]) >= 65 or n["quits"] >= 2:
                self.add(
                    "confusion_wall",
                    name,
                    self.samples.get(name, []),
                    f"{n['confusion']} / 100 · DNF {n['quits']}",
                )
        issues = sorted(
            self.issues.values(), key=lambda i: (i["severity"], i["node"], i["type"])
        )
        for i in issues:
            self.node(i["node"])["bugs"].append(i["type"])
        counts = Counter(i["severity"] for i in issues)
        health = max(
            0, 100 - sum(counts[f"P{i}"] * w for i, w in enumerate([18, 9, 4, 1]))
        )
        nodes = (
            [self.nodes[x] for x in self.graph]
            if self.graph
            else list(self.nodes.values())
        )

        def pct(seq):
            return round(100 * sum(seq) / len(seq), 1) if seq else 0

        coverage = dict(
            scenes=pct([n["visits"] > 0 for n in nodes]),
            endings=pct([n["visits"] > 0 for n in nodes if n["ending"]]),
            choices=pct([a["count"] > 0 for n in nodes for a in n["choices"].values()]),
        )
        return dict(
            health=health,
            grade=next(g for t, g in zip([90, 80, 70, 60, 0], "ABCDF") if health >= t),
            coverage=coverage,
            counts=counts,
            findings=issues,
            nodes=list(self.nodes.values()),
            edges=[[x, y, v] for (x, y), v in self.edges.items()],
            runs=runs,
            warnings=warnings,
            verification=dict(complete=self.complete, states=self.states),
        )


def frame_from_cycle(f):
    return dict(f, action=None, label="")
