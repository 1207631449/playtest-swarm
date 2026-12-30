import argparse, sys
from pathlib import Path
from .adapters.registry import create, REGISTRY
from .demo_gen import generate
from .report import render
from .swarm import run_swarm
from .personas import PERSONAS


def execute(
    target,
    out,
    adapter="auto",
    lang="zh",
    theme="command",
    single_file=False,
    zip=False,
    **options,
):
    game = create(target, adapter, Path(out) / "media")
    try:
        report = run_swarm(game, **options)
    finally:
        game.close()
    render(report, out, lang, theme, single_file, zip)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(prog="playtest-swarm")
    sub = parser.add_subparsers(dest="cmd", required=True)
    studio = sub.add_parser("studio")
    studio.add_argument("--port", type=int, default=18095)
    studio.add_argument("--no-browser", action="store_true")
    for name in ("demo", "run"):
        p = sub.add_parser(name)
        p.add_argument("-o", "--out", required=True, type=Path)
        p.add_argument("--lang", choices=["zh", "en"], default="zh")
        p.add_argument("--theme", choices=["command", "editorial"], default="command")
        p.add_argument("--single-file", action="store_true")
        p.add_argument("--zip", action="store_true")
    p.add_argument("target")
    p.add_argument("--adapter", choices=["auto", *REGISTRY, "browser"], default="auto")
    p.add_argument("--personas", nargs="+", help=", ".join(PERSONAS))
    for key, value in [("runs-per-persona", 3), ("max-steps", 40), ("seed", 42)]:
        p.add_argument("--" + key, type=int, default=value)
    p.add_argument(
        "--llm-provider", choices=["none", "openai", "gemini"], default="none"
    )
    for key in ("model", "base-url", "api-key"):
        p.add_argument("--llm-" + key)
    p.add_argument("--fail-on", choices=["none", "p0", "p1", "p2"], default="none")
    opts = vars(parser.parse_args(argv))
    cmd = opts.pop("cmd")
    if cmd == "studio":
        from .studio import serve

        return serve(**opts)
    threshold = opts.pop("fail_on", "none")
    if opts.get("personas"):
        opts["personas"] = ",".join(opts["personas"]).split(",")
    try:
        if cmd == "demo":
            opts["target"] = generate(opts["out"])
        r = execute(**opts)
    except Exception as exc:
        print(
            "Run failed:",
            type(exc).__name__ if opts.get("llm_api_key") else str(exc),
            file=sys.stderr,
        )
        return 2
    print(opts["out"] / "index.html", r["grade"], r["health"], dict(r["counts"]))
    return int(
        threshold != "none"
        and any(i["severity"] <= threshold.upper() for i in r["findings"])
    )
