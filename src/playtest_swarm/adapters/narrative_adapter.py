import re
from html.parser import HTMLParser
from pathlib import Path
from .cutscene_adapter import CutsceneAdapter, decode


class TwineParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.passages = {}
        self.start = "1"
        self.title = ""
        self.current = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "tw-storydata":
            self.start = a.get("startnode", "1")
            self.title = a.get("name", "")
        if tag == "tw-passagedata":
            self.current = a["name"]
            self.passages[self.current] = [a.get("pid"), ""]
        elif self.current:
            self.passages[self.current][1] += self.get_starttag_text()

    def handle_endtag(self, tag):
        if tag == "tw-passagedata":
            self.current = None

    def handle_data(self, data):
        if self.current:
            self.passages[self.current][1] += data


def twine(text):
    parser = TwineParser()
    parser.feed(text)
    spec = {"title": parser.title, "scenes": {}}
    for name, (pid, body) in parser.passages.items():
        if pid == parser.start:
            spec["start"] = name
        opts = []
        changes = [
            a or b
            for a, b in re.findall(r"<<set\s+(.*?)>>|\(set:\s*(.*?)\)", body, re.I)
        ]
        guard = None
        for m in re.finditer(
            r"<<if\s+(.*?)>>|<<(/if|endif)>>|\(if:\s*(.*?)\)\s*\[|\[\[(.*?)\]\]|\]",
            body,
            re.S,
        ):
            a, _, b, link = m.groups()
            if link is None:
                guard = a or b
                continue
            parts = re.split(r"->|<-|\|", link, maxsplit=1)
            opts.append(
                dict(text=parts[0].strip(), target=parts[-1].strip(), when=guard)
            )
        spec["scenes"][name] = dict(
            text=re.sub(r"<<.*?>>|\[\[.*?\]\]|\((?:if|set):.*?\)", "", body).strip(),
            on_enter=changes,
            choices=opts,
            ending=not opts,
        )
    return spec


def ink(data):
    root = data.get("root", data.get("knots"))
    scenes = {}

    def visit(name, block):
        if isinstance(block, dict) and ("choices" in block or "text" in block):
            scenes[name] = block
            return
        if not isinstance(block, list):
            return
        s = scenes[name] = {"choices": []}
        words = []
        for tok in block:
            if isinstance(tok, str) and tok.startswith("^"):
                words.append(tok[1:])
            elif isinstance(tok, str) and tok in ("end", "done"):
                s["ending"] = True
            elif isinstance(tok, dict):
                if "*" in tok:
                    s["choices"].append(
                        dict(text=words.pop() if words else tok["*"], target=tok["*"])
                    )
                elif "->" in tok:
                    s["next"] = tok["->"]
                else:
                    for k, v in tok.items():
                        if isinstance(v, list):
                            visit(k, v)
        s["text"] = " ".join(words)
        if s["choices"] or "next" in s:
            s["ending"] = False

    if isinstance(root, list):
        visit("root", root)
        if root and isinstance(root[0], list):
            visit("root", root[0])
    else:
        for k, v in root.items():
            visit(k, v)
    return {"scenes": scenes, "start": data.get("start") or next(iter(scenes))}


class NarrativeAdapter(CutsceneAdapter):
    def __init__(self, target):
        if isinstance(target, dict):
            data = target
        else:
            p = Path(target)
            text = p.read_text(encoding="utf-8-sig")
            data = twine(text) if p.suffix.lower() == ".html" else decode(text)
        if "root" in data or "knots" in data:
            data = ink(data)
        super().__init__(data)
