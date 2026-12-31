# `playtest-swarm` 架构与实现详解

> 本文档说明 **`playtest-swarm` v0.1.0（多性格 AI 玩家试玩与卡关体检引擎）** 的双栖适配架构、多性格蜂群调度、有界状态空间验证器（BFS）、真机 Chromium 驱动与交互式指挥台报告实现。

---

## 1. 设计哲学与核心取舍

普通静态图工具抓不到“玩家看不懂谜题所以弃坑”或“真实网页运行报错”，而纯 LLM 截图乱点又慢、贵且无法证明某个隐藏结局“绝对不可达”。`playtest-swarm` 采用 **“确定性验证内核 + 多性格 Agent 蜂群”** 的混合架构：

1. **统一环境抽象（`BaseGameAdapter`）**：把“游戏”抽象成类强化学习/Agent 环境的 `reset() / observe() / step(action_id)` 接口，外加可选的 `snapshot() / restore()` 无损快照回滚——同一套蜂群引擎既能在毫秒级无头沙盒里狂跑 `cutscene` / Twine / Ink / YAML，也能无缝拉起真实 Chromium 玩任何 HTML5/Web 游戏。
2. **玩家试玩与数学验证分工协作**：
   - **5 性格 AI 玩家蜂群**负责模拟真实玩家行为习惯、产生困惑/挫败感与 DNF 弃坑热力图、并探索高概率游玩路径；
   - **独立有界 BFS 状态空间验证器**（无头模式下默认探索最多 5,000 个含变量的复合状态）负责给出严格证明：区分“玩家没碰巧走到”还是“数学上绝对不可达”、定位所有无出口死循环岛屿与被严格支配的废选项。
3. **离线默认 0 API 费，在线可选语义增强**：内置带随机种子的确定性性格策略（CI 100% 可复现），同时可按需切换 OpenAI 兼容或 Gemini 模型，严格遵循“只喂当前可见观察与有限记忆、绝不剧透源码”的沙盒边界。
4. **每个 Bug 必须可复现**：每一条 P0/P1 诊断都保留最短动作轨迹，并自动生成独立可执行的 Python 复现脚本（无头适配器脚本或完整自包含 Playwright 脚本）。

---

## 2. 整体系统架构图

```mermaid
flowchart LR
    subgraph Targets["被测游戏目标"]
        CS["cutscene story.json / .md"]
        NAR["YAML / JSON / Twine 2 HTML / Ink JSON"]
        WEB["任意 HTML5 游戏目录或在线 URL"]
    end

    subgraph Adapters["统一插件适配层 (adapters/)"]
        REG["registry.py (自动识别与分发)"]
        CA["cutscene_adapter.py + expressions.py (快照/回滚)"]
        NA["narrative_adapter.py (Twine / Ink 标准化)"]
        BA["browser_adapter.py (Range 206 静态服 + Playwright Chromium)"]
    end

    subgraph Swarm["多性格试玩蜂群与审计核心"]
        PER["personas.py (5 性格参数: 目标/耐心/记忆容量)"]
        BRN["brain.py (离线确定性策略 / 可选 stdlib LLM + 自动降级)"]
        SWM["swarm.py (多轮隔离调度 + 全收集分叉回溯)"]
        AUD["auditor.py (7 类 Bug 归类 + 最短轨迹 + 有界 BFS 证明 + 健康分)"]
    end

    subgraph Outputs["指挥台报告与入口"]
        REP["report/__init__.py + report.js/css (SVG 热力图 / 复现工作台 / 剧场)"]
        CLI["cli.py (run / demo / studio / --fail-on CI 门禁)"]
        STU["studio.py + studio/* (本机严苛 CSP 可视化工作台)"]
    end

    CS --> REG --> CA
    NAR --> REG --> NA
    WEB --> REG --> BA
    CA & NA & BA <--> SWM
    PER --> BRN <--> SWM
    SWM --> AUD
    CA & NA -- "snapshot/restore" --> AUD
    AUD --> REP
    CLI --> SWM
    STU --> SWM
```

---

## 3. 输入 → 观察与轨迹模型 → 输出 数据流动

### 3.1 环境交互协议（[src/playtest_swarm/adapters/base.py](src/playtest_swarm/adapters/base.py)）
- **`Observation`**：每一步环境向 Agent 暴露的唯一合法视野，包含：
  - `state_id`（场景 ID 或页面状态指纹）、`text`（当前提示文本）、`actions: list[Action]`（可见可交互选项列表，含 `id/text/clue_hint/noisy/default/auto`）、`vars`（当前可见状态变量）、`ending`、`ending_title`、`error`、`dom_hash`、`screenshot`。
  - **`key()` 复合状态键**：`(state_id, canonical_json(vars), dom_hash)`——精确区分“同一个房间但不同背包/变量状态”，既支撑死循环检测，也支撑无头 BFS 状态去重。
- **`StepResult`**：返回下一步 `Observation` 与 `noop: bool`（点击后复合状态键是否零变化，用于判定死按钮）。

### 3.2 蜂群执行数据流（[src/playtest_swarm/swarm.py](src/playtest_swarm/swarm.py)）
1. **5 性格串行/多轮隔离执行**（`speedrunner` / `completionist` / `chaos` / `story_reader` / `optimizer`）：
   - 每局独立维护个人短期记忆 `memory`（截断至 `Persona.memory` 步）、本局重复访问计数 `seen`、以及累计挫败度 `frustration`。
   - 跨局仅共享“团队访问频次 `shared`”和“历史观测收益 `gains`”，不泄露未探索场景。
   - **全收集强迫症（`completionist`）快照分叉**：在支持 `supports_snapshot` 的无头适配器中，遇到未探索分支时自动把 `(game.snapshot(), trace, action_id, state_key)` 压入队列；一条线走到结局、软锁或已穷尽时，直接 `game.restore(snap)` 毫秒回溯分叉，高效榨干全部分支。
   - **弃坑（DNF）机制**：当 `frustration >= persona.patience`（非分叉模式）时，模拟真实玩家怒退游戏，标记该局 `status = "DNF"` 并递增当前节点弃坑数 `quits`。
2. **决策大脑（[src/playtest_swarm/brain.py](src/playtest_swarm/brain.py)）**：
   - 自动跳转节点（`auto=True`）零耗时直通。
   - 若配置 `llm_provider="openai"` 或 `"gemini"`，通过 Python stdlib `urllib.request` 发送裁剪后的当前观察与有限记忆（禁止传完整剧本），严格校验返回的 JSON Schema 与值域，并检查文本不含 API Key；任何网络/超时/格式异常均自动静默降级至离线策略并记录脱敏警告。
   - 离线模式按 5 种性格内置确定性打分函数 + 线索/晦涩选项困惑度计算（如无提示的 `符文 Ⅰ/Ⅱ/Ⅲ` 或重复滞留会拉升 `confusion` 与 `frustration`）。

### 3.3 确定性审计与有界 BFS（[src/playtest_swarm/auditor.py](src/playtest_swarm/auditor.py)）
蜂群跑完后，若适配器支持快照，`Auditor.verify(state_limit=5000)` 执行独立广度优先搜索：
1. **前驱指针压缩**：只存 `parents[key] = (prev_key, frame)`，不存每条根到节点路径副本，内存可控且自动得到**最短复现路径**。
2. **死循环证明**：当 BFS 在 5,000 状态内完整穷举完毕后，利用反向图从所有结局/报错终态做反向可达剥离（剔除所有“还能逃出去”的安全状态），对剩余的孤立强闭环精确提取 `infinite_loop` 环路轨迹。
3. **不可达与支配项证明**：
   - 声明在图谱中但从未被 BFS 触达的节点 → 确证为 `unreachable_ending` 或 `unreachable_node`（P1）；若 BFS 触达 5,000 状态上限截断，则发出警告而绝不妄下“不可达”结论。
   - 同一选项在所有可行状态下都不改变状态（且再次点击仍 `noop`）→ `dead_button`（P2）；永远无法满足 `when` 条件、从未被玩家试过、或被等价/高分结局选项严格支配 → `dead_choice`（P3）。
4. **健康分公式**：满分 100，按 `P0 × 18 + P1 × 9 + P2 × 4 + P3 × 1` 扣分（下限 0），对应评级 `A (≥90) / B (≥80) / C (≥70) / D (≥60) / F (<60)`。

### 3.4 浏览器真机适配细节（[src/playtest_swarm/adapters/browser_adapter.py](src/playtest_swarm/adapters/browser_adapter.py)）
- **内置 HTTP Byte-Range（`206 Partial Content`）静态服**：当目标为本地 HTML5 游戏目录时，绑定 `127.0.0.1:0` 启动隔离静态服，完整支持 `Range: bytes=start-end`，解决 Chromium 对本地 MP4 拒绝 `currentTime` 跳转的问题。
- **`cutscene` 真机专属同步加速**：自动识别 `window.__cutsceneDebug` / `#start` + `#options`，点击开始后同步等待 `switches.length` 递增确认异步切镜完成，再仅对当前活跃 `<video>` 静音加速跳转至结尾，毫秒级直达选项或 `#finish` 结局，自动捕获真实 PNG 截图并生成可独立运行的 `repro.py`。

---

## 4. 核心模块逐一拆解

| 模块路径 | 核心职责与实现细节 |
| :--- | :--- |
| [src/playtest_swarm/adapters/base.py](src/playtest_swarm/adapters/base.py) | `Action`、`Observation`、`StepResult`、`BaseGameAdapter` 统一抽象协议。 |
| [src/playtest_swarm/adapters/expressions.py](src/playtest_swarm/adapters/expressions.py) | 同时支持 `cutscene` AST 列表表达式与人类可读字符串表达式（如 `sanity >= 5 and has_lantern == true`）的安全求值器与变量变更器。 |
| [src/playtest_swarm/adapters/cutscene_adapter.py](src/playtest_swarm/adapters/cutscene_adapter.py) | 解析 `cutscene` `story.json`、目录及 `.md` 剧本，实现 O(1) 快照与精准变量状态机。 |
| [src/playtest_swarm/adapters/narrative_adapter.py](src/playtest_swarm/adapters/narrative_adapter.py) | 解析 Playtest YAML/JSON、Twine 2 `<tw-storydata>`（含 SugarCube/Harlowe 基础条件赋值）与 Ink JSON。 |
| [src/playtest_swarm/adapters/browser_adapter.py](src/playtest_swarm/adapters/browser_adapter.py) | 可选 Playwright Chromium 驱动、Byte-Range 静态服、JS/404 报错采集、PNG 截图、独立 Playwright 复现脚本生成。 |
| [src/playtest_swarm/adapters/registry.py](src/playtest_swarm/adapters/registry.py) | `auto` 模式目标嗅探（URL/目录/后缀/Twine 标签自动路由）与插件注册表。 |
| [src/playtest_swarm/personas.py](src/playtest_swarm/personas.py) & [brain.py](src/playtest_swarm/brain.py) | 5 大性格定义、确定性离线策略、困惑/挫败计算、安全受限 LLM 调用与降级。 |
| [src/playtest_swarm/swarm.py](src/playtest_swarm/swarm.py) & [auditor.py](src/playtest_swarm/auditor.py) | 蜂群调度、分叉探索、7 类 Bug 审计、有界 BFS 穷举、最短复现器与健康分计算。 |
| [src/playtest_swarm/demo_gen.py](src/playtest_swarm/demo_gen.py) | 同源生成《迷雾古宅 / Mist Manor》的 YAML/JSON 与可玩 HTML5 双版本（含 5 类预埋 Bug 版与 0 Bug 干净对照版）。 |
| [src/playtest_swarm/report/__init__.py](src/playtest_swarm/report/__init__.py) & [report.js](src/playtest_swarm/report/report.js) | 交互式指挥台报告渲染器、单文件 Base64 内联 HTML、GitHub Pages ZIP 导出。 |
| [src/playtest_swarm/cli.py](src/playtest_swarm/cli.py) & [studio.py](src/playtest_swarm/studio.py) | CLI（含 `--fail-on p0/p1/p2` 退出码门禁）与严苛 CSP 本机 Studio 工作台。 |

---

## 5. 交互式报告前端与安全边界

- **指挥台报告（[report.js](src/playtest_swarm/report/report.js) / [report.css](src/playtest_swarm/report/report.css)）**：
  - 顶部健康环 + 原生 `<progress>` 覆盖率条（零内联样式，100% 满足 `style-src 'self'` 严苛 CSP）+ 严重度分布。
  - **01 探索与摩擦图**：分层 SVG 有向图（自动路由回边与自环），支持切换「热力图 / 困惑度 / Bug 定位」三层着色，点击任意节点联动右侧检查器查看各性格访问次数、选项去向与现场截图灯箱。
  - **02 问题与复现工作台**：按 `P0–P3` 筛选，点击即高亮地图节点并提供逐步回放步进器（实时展示每一步 `vars` JSON 状态、Agent 内心独白、截图）与一键复制复现脚本。
  - **03 玩家剧场 & 04 结局矩阵**：5 性格挫败曲线 SVG 折线图、逐局台词日志以及各性格结局解锁矩阵；支持暗夜指挥台/纸感典藏双主题与中英文瞬切。
- **安全护栏**：Studio 仅绑 `127.0.0.1`，严格校 `Host`/`Origin`/`Referer`/`Sec-Fetch-Site`，限制上传 12 MiB / ZIP 解压 48 MiB 与 Windows 保留文件名，API Key 绝不落盘或写入导出报告；前端零 `innerHTML` / `eval`。
- **扩展新适配器**：继承 `BaseGameAdapter` 并注册到 `REGISTRY`，详见 [CONTRIBUTING_ADAPTERS.md](CONTRIBUTING_ADAPTERS.md)。
