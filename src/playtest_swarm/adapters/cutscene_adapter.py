import json, re
from pathlib import Path
from copy import deepcopy
from .base import Action, Observation, StepResult, BaseGameAdapter
from .expressions import expression, mutate


def decode(text):
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        try:
            import yaml
        except ImportError:
            raise ValueError("Install PyYAML or supply JSON") from None
        return yaml.safe_load(text)


def markdown(text):
    meta = {}
    front = re.match(r"^---\s*\n(.*?)\n---[ \t]*\n", text, re.S)
    if front:
        meta = decode(front[1]) or {}
        text = text[front.end() :]
    scenes = meta["scenes"] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("# "):
            name = re.sub(r"^scene[: ]+", "", line[2:]).strip().split()[0]
            scene = scenes[name] = {"choices": []}
        elif "->" in line and line.startswith("-"):
            label, tail = line[1:].split("->", 1)
            choice = {"text": label.strip(), "target": tail.split("[")[0].strip()}
            for k, v in re.findall(r"\[(when|set)\s+([^\]]+)\]", tail):
                choice[k] = v
            scene["choices"].append(choice)
        elif line.startswith("-") and "on_enter" in scene:
            scene["on_enter"] += ";" + line[1:].strip()
        elif ":" in line:
            key, val = line.split(":", 1)
            val = val.strip()
            scene[key] = (
                {"false": False, "true": True}.get(val.lower(), val)
                if key == "ending"
                else val
            )
    return meta


def normalize(spec):
    raw = spec.get("scenes") or spec.get("rooms") or spec["nodes"]
    if isinstance(raw, list):
        raw = {str(n["id"]): n for n in raw}
    scenes = {}
    for k, s in raw.items():
        if isinstance(s, list):
            s = {"choices": s}
        opts = (
            s.get("choices")
            or s.get("options")
            or s.get("links")
            or s.get("edges")
            or []
        )
        if isinstance(opts, dict):
            opts = [
                dict(v, id=t) if isinstance(v, dict) else dict(text=t, target=v)
                for t, v in opts.items()
            ]
        opts = opts + [
            e
            for e in spec.get("edges", [])
            if str(e.get("from", e.get("source"))) == str(k)
        ]
        if not opts and s.get("next") not in (None, ""):
            opts = [
                dict(text="Continue · 继续", target=s["next"], default=True, auto=True)
            ]
        choices = {}
        for i, c in enumerate(opts):
            if isinstance(c, str):
                c = dict(text=c, target=c)
            aid = str(c.get("id", i))
            if aid in choices:
                raise ValueError("Duplicate action " + aid)
            target = c.get("target", c.get("to", c.get("goto", c.get("next"))))
            choices[aid] = {
                **c,
                "text": str(c.get("text", c.get("label", ""))),
                "target": str(target),
            }
        scenes[str(k)] = {
            **s,
            "choices": choices,
            "ending": s.get("ending", s.get("terminal", k in spec.get("endings", []))),
        }
    return scenes


class CutsceneAdapter(BaseGameAdapter):
    supports_snapshot = True

    def __init__(self, target):
        if isinstance(target, dict):
            spec = target
        else:
            p = Path(target)
            if p.is_dir():
                p = p / "story.json"
            text = p.read_text(encoding="utf-8-sig")
            spec = markdown(text) if p.suffix.lower() == ".md" else decode(text)
        self.title = str(
            spec.get("title") or (Path(target).stem if not isinstance(target, dict) else "")
        )
        self.scenes = normalize(spec)
        self.start = str(
            spec.get(
                "start",
                spec.get("start_scene", spec.get("entry", next(iter(self.scenes)))),
            )
        )
        variables = (
            spec.get("vars") or spec.get("variables") or spec.get("initial_vars") or {}
        )
        if isinstance(variables, list):
            variables = {v["name"]: v for v in variables}
        self.initial = {
            k: (
                v.get("initial", v.get("default", v.get("value")))
                if isinstance(v, dict)
                and any(x in v for x in ("initial", "default", "value"))
                else v
            )
            for k, v in variables.items()
        }

    def graph_spec(self):
        return self.scenes

    def reset(self):
        self.vars = deepcopy(self.initial)
        self.error = ""
        return self._enter(self.start)

    def _enter(self, target):
        self.current = target
        try:
            if target not in self.scenes:
                raise ValueError("Missing scene " + target)
            mutate(self.scenes[target].get("on_enter"), self.vars)
        except Exception as exc:
            self.error = str(exc)
        return self.observe()

    def observe(self):
        s = self.scenes.get(self.current, {})
        end = s.get("ending")
        obs = Observation(
            self.current,
            str(s.get("prompt") or s.get("text") or s.get("title") or ""),
            vars=deepcopy(self.vars),
            ending=bool(end),
            ending_title=str(
                s.get("ending_title") or (end if isinstance(end, str) else "")
            ),
            error=self.error,
        )
        if not end and not self.error:
            try:
                for aid, c in s["choices"].items():
                    if c.get("when") in (None, "") or expression(c["when"], self.vars):
                        obs.actions.append(
                            Action(
                                aid,
                                c["text"],
                                str(c.get("clue_hint") or ""),
                                bool(c.get("noisy")),
                                bool(
                                    c.get("default")
                                    or str(s.get("default")) in (aid, c["target"])
                                ),
                                bool(c.get("auto")),
                            )
                        )
            except Exception as exc:
                obs.error = self.error = str(exc)
                obs.actions.clear()
        return obs

    def step(self, action_id):
        before = self.observe()
        if action_id not in [a.id for a in before.actions]:
            raise ValueError("Invalid action")
        c = self.scenes[self.current]["choices"][action_id]
        if c.get("dead_noop"):
            return StepResult(before, True)
        try:
            mutate(c.get("set") or c.get("mutations") or c.get("effects"), self.vars)
        except Exception as exc:
            self.error = str(exc)
            return StepResult(self.observe())
        after = self._enter(c["target"])
        return StepResult(after, not after.error and after.key() == before.key())

    def snapshot(self):
        return self.current, deepcopy(self.vars), self.error

    def restore(self, snap):
        self.current, self.vars, self.error = deepcopy(snap)
