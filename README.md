# Playtest Swarm · 试玩蜂群

**Multi-Persona AI Game Playtester & Softlock/Friction Auditor**

Unleash five AI player personas on an interactive film, branching story or live HTML5 game. Inspect where players quit, replay failures and distinguish missed endings from impossible ones.

[🧪 线上体检战报（迷雾古宅 · Grade F）](https://1207631449.github.io/playtest-swarm/) · [🎬 实测《雨夜第七号》战报（Grade A）](https://1207631449.github.io/playtest-swarm/nocturne/) · [🎮 亲自试玩埋雷古宅](https://1207631449.github.io/playtest-swarm/mist_manor/) · [Adapter guide](CONTRIBUTING_ADAPTERS.md) · [MIT](LICENSE)

![Playtest Swarm · 迷雾古宅探索与摩擦热力图](assets/preview_report_top.png)

| 问题复现工作台（最小复现序列 + 状态变量 Diff） | 实测 `cutscene` 互动影游《雨夜第七号》（100/100 Grade A） |
| :---: | :---: |
| ![Findings & Replay Workbench](assets/preview_report_workbench.png) | ![Nocturne 07 Clean Audit](assets/preview_nocturne_report.png) |

![Playtest Swarm Studio 本地工作台](assets/preview_studio.png)

## 先试一局 / Quickstart

Python 3.11+ and PyYAML. From the repository root run

```sh
python -m pip install -e .
playtest-swarm demo -o out --single-file --zip
playtest-swarm studio
```

Windows 用户也可以双击 **启动 Playtest Swarm Studio.bat**。点击「加载迷雾古宅」，再选「开始测试」。报告支持即时切换中英文、主题、节点检查、逐步复现与打印。关闭服务前下载报告，Studio 退出后会清理临时目录。

Open `out/index.html` locally, share `out/playtest-report.html` offline or unpack `out/playtest-report.zip` into a Pages publishing directory. The ZIP includes `.nojekyll`. CI can read `report.json`. Demo also writes `mist_manor/game.json`, YAML and a playable `index.html`. For a fixed fixture use `generate("out-clean", clean=True)` from `playtest_swarm.demo_gen`.

| Mist Manor / 迷雾古宅 | Expected evidence |
| --- | --- |
| Locked attic without brass key | P0 softlock |
| Library lever | P0 missing crypt / live ReferenceError |
| Suspicious butler | P1 two-room cycle |
| True dawn | P1 unreachable, sanity capped at 4 |
| Vault | P2 confusion and unresponsive controls |

## cutscene → playtest-swarm

Audit the Markdown draft while writing, compile it with [`cutscene`](https://github.com/1207631449/cutscene) (our sibling open-source interactive FMV compiler), then verify both the compiled story graph and the live Chromium HTML5 video player:

```sh
playtest-swarm run film.md -o out/draft --adapter cutscene
playtest-swarm run film/story.json -o out/compiled --fail-on p1
python -m pip install -e ".[browser]"
python -m playwright install chromium
playtest-swarm run film -o out/player --adapter browser --single-file
playtest-swarm run http://127.0.0.1:8080/ -o out/live --adapter browser
```

目录中同时存在 story.json 与 index.html 时，auto 优先采用剧情图。浏览器模式请明确选择 browser。播放器会尝试点击 #start、加速视频，并读取调试状态与可见选项。自动 next 在轨迹中占用一步，便于定位自动跳转循环。

## Formats

```yaml
start: porch
vars: {keys: 0}
rooms:
  porch:
    prompt: A key hangs by the door.
    on_enter: keys += 1
    choices:
      - text: Unlock
        target: garden
        when: keys >= 1
        set: keys -= 1
        clue_hint: Use the brass key
  garden:
    ending: true
    ending_title: Fresh air
```

JSON accepts the same shape. A map in `set` assigns literal values. Strings use simple assignments or arithmetic updates. Use quoted string literals in expressions. YAML is optional for JSON-only use from source. Generic graphs accept `nodes` and `edges` with from/to. Twine 2 HTML supports simple links, passage-entry assignments and basic conditional links. Ink JSON supports basic named containers, literal text, choice points and direct diverts. Dynamic macros, nested conditionals, arbitrary story JavaScript and full Ink VM semantics require testing the exported HTML player. Pass a directory with index.html for live testing. Visible DOM controls are required for browser interaction. Canvas-only, timed and asynchronous games can need custom adapters.

## CLI

```text
playtest-swarm run TARGET -o DIR
  [--adapter auto|cutscene|narrative|browser]
  [--personas speedrunner completionist chaos story_reader optimizer]
  [--runs-per-persona 3] [--max-steps 40] [--seed 42]
  [--llm-provider none|openai|gemini] [--llm-model MODEL]
  [--llm-base-url URL] [--llm-api-key KEY] [--fail-on none|p0|p1|p2]
playtest-swarm demo -o DIR
  Shared run/demo flags
  [--lang zh|en] [--theme command|editorial] [--single-file] [--zip]
playtest-swarm studio [--port 18095] [--no-browser]
```

Exit codes are 0 for success, 1 when a finding meets or exceeds the selected severity, 2 for CLI/input errors. Run copied headless repros with `python repro.py TARGET`. For a local browser repro, pass the original game directory as TARGET.

## Architecture / 验证边界

```text
 CLI / loopback Studio
        │
        ├── adapter registry ── cutscene / narrative / Chromium
        │                        ↕ observations + actions
        ├── swarm ───────────── personas + bounded memory + optional LLM
        │                        ↓ traces, screenshots, forks
        └── auditor ─────────── BFS + findings → JSON / HTML / Pages
```

Speedrunner prioritizes progress. Completionist forks saved states. Chaos samples with a seed. Story reader follows clues. Optimizer learns observed gains. Default decisions run locally. Reports show player coverage. The independent headless verifier explores up to 5,000 distinct states, including variables. Only a completed search establishes unreachability within the adapter model. Browser coverage uses observed screens only. Live loops and friction are heuristics. P3 includes untried choices, disabled gates and unchanged outcomes. Equivalent transitions and strictly lower terminal scores with identical other state are flagged as dominated. Health starts at 100 and loses 18/9/4/1 per P0/P1/P2/P3, floored at zero. Grade boundaries are 90/80/70/60.

仅测试可信游戏和获准测试的网址。浏览器会真实点击控件，可能触发外部操作。Studio 仅绑定本机，上传上限为 12 MiB，ZIP 解压上限为 48 MiB。上传的 HTML 会执行脚本。请先检查报告里的截图、地址、游戏变量和文字，再决定是否公开。

For optional model calls, prefer `OPENAI_API_KEY` or `GEMINI_API_KEY` over shell arguments. Studio requires an explicit key for model mode. Only use trusted endpoints. Current visible observations and recent decisions leave your machine. Provider errors fall back to local decisions. Credentials are excluded from report configuration.

## Development

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
node --check src/playtest_swarm/report/report.js
node --check src/playtest_swarm/studio/studio.js
python -m playtest_swarm demo -o out --single-file --zip
```
