"""Persona runs are isolated. Only visit counts and observed rewards cross runs."""

from collections import Counter, deque
import random
from .personas import PERSONAS
from .brain import decide
from .auditor import Auditor, frame


def run_swarm(
    game,
    personas=None,
    runs_per_persona=3,
    max_steps=40,
    seed=42,
    state_limit=5000,
    **cfg,
):
    who_list = personas or list(PERSONAS)
    if (
        any(p not in PERSONAS for p in who_list)
        or min(runs_per_persona, max_steps, state_limit) < 1
    ):
        raise ValueError("Invalid run settings")
    audit = Auditor(game)
    rng = random.Random(seed)
    shared = Counter()
    gains = {}
    warnings = []
    runs = []
    for who in who_list:
        personal = Counter()
        explored = set()
        forks = deque()
        queued = set()
        for _ in range(runs_per_persona):
            if queued.issubset(explored):
                forks.clear()
                explored.clear()
                queued.clear()
            o = game.reset()
            trace = []
            memory = []
            frustration = 0
            seen = Counter()
            status = "LIMIT"
            transcript = []
            endings = []
            fork = who == "completionist" and game.supports_snapshot
            forced = None
            for turn in range(max_steps + 1):
                stop = o.error or o.ending or not o.actions
                repeated = seen[o.key()] >= 3
                if (
                    stop
                    or repeated
                    or turn == max_steps
                    or (
                        fork
                        and forced is None
                        and all((o.key(), a.id) in explored for a in o.actions)
                    )
                ):
                    end = frame(o)
                    audit.visit(o, who)
                    transcript.append(end)
                    audit.terminal(o, trace + [end])
                    if o.ending:
                        endings.append(o.state_id)
                    if stop:
                        status = "ERROR" if o.error else "END" if o.ending else "LOCK"
                    elif repeated:
                        status = "LOOP"
                        if (
                            not game.supports_snapshot
                            and len({f["state"] for f in trace[-3:]}) > 1
                            and all(
                                len(audit.node(f["state"])["choices"]) == 1
                                for f in trace[-3:]
                            )
                        ):
                            audit.add(
                                "infinite_loop",
                                o.state_id,
                                trace + [end],
                                "Repeated live state",
                            )
                    if not fork or turn == max_steps:
                        break
                    while forks:
                        snap, prior, aid, key = forks.popleft()
                        if (key, aid) not in explored:
                            break
                    else:
                        if status == "LIMIT":
                            status = "EXPLORED"
                        break
                    game.restore(snap)
                    o = game.observe()
                    trace = prior[:]
                    forced = aid
                    seen = Counter()
                    frustration = 0
                    memory = []
                    transcript.append(
                        dict(frame(o), inner_thought="回溯 · Restore snapshot")
                    )
                seen[o.key()] += 1
                d = decide(
                    who,
                    o,
                    memory,
                    shared,
                    personal,
                    gains,
                    rng,
                    frustration,
                    cfg,
                    warnings,
                )
                if fork:
                    available = [
                        a for a in o.actions if (o.key(), a.id) not in explored
                    ]
                    proposed = o.actions[d["action_index"]]
                    if forced is not None or proposed not in available:
                        chosen = next(
                            (a for a in available if a.id == forced), available[0]
                        )
                        d.update(
                            action_index=o.actions.index(chosen),
                            inner_thought="探索未选分支 · Fork → " + chosen.text,
                        )
                    forced = None
                    for a in available:
                        pair = o.key(), a.id
                        if pair not in queued:
                            forks.append((game.snapshot(), trace[:], a.id, o.key()))
                            queued.add(pair)
                a = o.actions[d["action_index"]]
                frustration = d["frustration"]
                if max(d["confusion"], frustration) >= 65 and hasattr(game, "capture"):
                    game.capture(o)
                audit.visit(o, who, d)
                n = audit.node(o.state_id)
                evidence = trace + [frame(o, None, d)]
                if o.state_id not in audit.samples or d["confusion"] > audit.samples[
                    o.state_id
                ][-1].get("confusion", 0):
                    audit.samples[o.state_id] = evidence
                if frustration >= PERSONAS[who].patience and not fork:
                    status = "DNF"
                    n["quits"] += 1
                    transcript.append(evidence[-1])
                    break
                k = o.state_id, a.id
                explored.add((o.key(), a.id))
                personal[k] += 1
                shared[k] += 1
                memory.append((o.state_id, a.text))
                memory = memory[-PERSONAS[who].memory :]
                f = frame(o, a, d)
                transcript.append(f)
                trace.append(f)
                result = game.step(a.id)
                to = result.observation
                reward = sum(
                    v - o.vars.get(key, 0)
                    for key, v in to.vars.items()
                    if type(v) in (int, float)
                    and type(o.vars.get(key, 0)) in (int, float)
                )
                gains[k] = reward + 10 * to.ending - 10 * bool(to.error)
                audit.edges[o.state_id, to.state_id] += 1
                n["choices"][a.id]["count"] += 1
                n["choices"][a.id]["target"] = to.state_id
                if result.noop:
                    frustration = min(100, frustration + 20)
                    if hasattr(game, "capture"):
                        game.capture(to)
                        n["screenshot"] = to.screenshot
                    if not game.supports_snapshot:
                        retry = frame(
                            to,
                            a,
                            dict(
                                inner_thought="再次点击确认 · Confirm unchanged control"
                            ),
                        )
                        trace.append(retry)
                        transcript.append(retry)
                        audit.visit(to, who)
                        n["choices"][a.id]["count"] += 1
                        confirm = game.step(a.id)
                        to = confirm.observation
                        audit.edges[o.state_id, to.state_id] += 1
                        if confirm.noop:
                            if hasattr(game, "capture"):
                                game.capture(to)
                            audit.add(
                                "dead_button",
                                o.state_id,
                                trace + [frame(to)],
                                a.text,
                                a.id,
                            )
                o = to
            runs.append(
                dict(
                    persona=who,
                    name=PERSONAS[who].name,
                    status=status,
                    endings=endings,
                    steps=transcript,
                    series=[s.get("frustration", 0) for s in transcript],
                )
            )
    if game.supports_snapshot:
        audit.verify(state_limit)
        if not audit.complete:
            warnings.append("BFS limit reached · 无法证明不可达")
    report = audit.finish(runs, warnings)
    report.update(
        title=getattr(game, "title", "") or "",
        mode="Headless" if game.supports_snapshot else "Browser",
        brain="Offline" if cfg.get("llm_provider", "none") == "none" else "LLM",
        seed=seed,
    )
    return report
