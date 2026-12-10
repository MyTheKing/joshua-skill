# Codex、Gemini 与 Claude Code 协作与发布进阶手册

整体主控流程图与快速安装步骤见 [README](../README.md)；完整执行规范以 [team-workflow](../skills/team-workflow/SKILL.md) 为准。

## 多对多协同与派单方向

三端都能独立主控。一次任务由直接收到用户需求的会话负责最终验收。主控可以把独立工作派给两端，也可以让同一客户端的多个会话分别承接实现、验证或复核。接单方可以在本单授权内继续派子任务。每个子任务记录实际发起端、接单端、项目与任务编号，结果回到直接上游。可自行完成并验收的工作由本端完成。

| 入口 | 当前支持的方向 |
| --- | --- |
| cmux、macOS「终端」 | 已配置的 `codex`、`agy`、`claude` CLI 可互相派单，并按各自的任务 ID 收回执。 |
| macOS 桌面桥 | Codex 桌面与 Antigravity 桌面可双向派单。Claude Code CLI 可向这两个桌面端派单并读取回执。 |
| Orca | 使用已配置的 Codex 与 Antigravity 原生分屏和编排。 |

每条路径使用实际会话上可用且已获授权的客户端。桌面桥先核对收发两端的真实工作目录。例如，工作区根目录与它下面的仓库目录是两个不同的匹配项。Claude 的两条桌面桥及回执字段见 [Claude 工作流与桌面桥](../packages/claude/README.md)。

---

## 1. 仓库随包安装内容与宿主边界

本仓库以**三端独立客户端配置**与统一安装命令 `python3 sync.py sync --target auto` 发布以下内容（零个人路径，不打包通用业务 Skill，也不安装客户端本体）：

- **共享协作底座（`skills/`）**：`team-workflow`（含 macOS `Terminal.app` 跨端终端协作脚本 `scripts/terminal.py`）、`implementation-verification-loop` 与三端各自独立的用户级加载提示；
- **Codex 工作流（`packages/codex`）**：规则片段、Codex 主控工作流 Skill 与参考模板、`install.py` / `check.py` 校验，以及 `transport/` 传输与 Sidecar 桥接配套；
- **Gemini 工作流（`packages/gemini`）**：常驻规则、Gemini 主控工作流 Skill（含 A–F 模板与流程图）、`codex-app-bridge` / `codex-bridge` 桥接配套与 `install.py`；
- **Claude 工作流（`packages/claude`）**：`claude-team-workflow` Skill，`claude` 目标同步共享 Skills 并在 `~/.claude/CLAUDE.md`（或 `$CLAUDE_CONFIG_DIR/CLAUDE.md`）添加加载提示；
- **原生协作与桥接增强**：双端原生 Orca 指引（`orca.md`）、macOS `cmux` 派单组件（`cmux/` 与 `team_cmux` MCP）以及 macOS 桌面双向桥（`desktop/bundle/` 与 `desktop_setup.py`）。

| 层级 | 包含什么 | 由谁提供 | `sync.py` 是否安装 |
| --- | --- | --- | --- |
| **1. 共享 Skill 与加载提示** | `team-workflow`（含 `scripts/terminal.py`）、`implementation-verification-loop` Skill；Codex 用户级 `AGENTS.md`（或已有 `AGENTS.override.md`）独立标记块；Antigravity 独立 `always_on` 规则 `~/.gemini/config/rules/team-workflow.md`；Claude 的 `CLAUDE.md` 加载提示（均保留原有内容） | 本仓库 | **是**（所有目标均安装） |
| **2. `packages/codex`** | `codex-gemini-workflow`、`gemini-read-write` Skill 与参考/MCP 源码；规则 `codex-AGENTS.snippet.md`（写入 Codex 独立标记块）与 `gemini-helper.snippet.md`（写入 `~/.gemini/config/rules/gemini-helper.md`）；独立安装/校验 `install.py`、`check.py` 与 `transport/` 测试 | 本仓库 | **是**（`codex` / `antigravity` 目标对应同步） |
| **3. `packages/gemini`** | `gemini-codex-workflow`（含 A–F 模板与流程图）、`codex-app-bridge`、`codex-bridge`（含 `scripts/server.py` 与 `test_bridge.py`）Skill；常驻规则 `~/.gemini/config/rules/gemini-codex-workflow.md`；包内入口 `install.py` | 本仓库 | **是**（`antigravity` 目标同步） |
| **4. `packages/claude`** | `claude-team-workflow` Skill、Claude 用户级加载提示和桌面 MCP 注册模板 | 本仓库 | **是**（Skills 按所选入口同步，桌面 MCP 按所选派单方向注册） |
| **5. 协作通道组件（macOS 与 Orca）** | **Orca**：沿用工作区内所选 CLI 配置及双端 `orca.md` 原生指引；**`cmux`**：`~/.local/share/codex-gemini-config/cmux/`（`manager.py`、`shell.sh`、`codex-cmux`、`agy-cmux`、`claude-cmux`）与可用三端 `team_cmux` MCP；**`desktop`**：`~/.local/share/codex-gemini-config/desktop/`、`team_gemini_desktop`、`team_codex_desktop`、Antigravity Sidecar `codex-conversation-bridge` | 本仓库 | **是**（macOS 条件满足时 `--target auto` 可同时安装 `desktop` 与 `cmux`，也可显式单装；无独立 `orca` 目标） |
| **6. 客户端宿主与账号** | Codex 应用 / `codex` CLI、Antigravity 应用 / `agy` CLI、Claude Code / `claude` CLI、可选的 Orca / macOS cmux 及各自账号登录 | 同事自行下载与登录 | **否**（`detect` 只读检测） |

### 三端工作流文件

- **Codex 工作流（[packages/codex](../packages/codex/README.md)）**：
  - **规则**：`rules/codex-AGENTS.snippet.md`（按独立标记块合并至用户级 `~/.codex/AGENTS.md` 或 `AGENTS.override.md`）、`rules/gemini-helper.snippet.md`（同步至 `~/.gemini/config/rules/gemini-helper.md`）。
  - **工作流 Skill 与模板**：`skills/codex-gemini-workflow/SKILL.md`，以及 `references/` 下的 `constraints.md`（协作约束）、`design-handoff.md`（设计与实施派单）、`gemini-capabilities.md`（Gemini 能力表）、`orca.md`（Orca 原生分屏与逐级回执）、`routing.md`（多入口选路）和 stdio MCP `scripts/server.py`（`submit_task` / `read_result`）。
  - **传输与桥接配套（`transport/`）**：`gemini-read-write` Skill 及 `scripts/`（Sidecar 桥 `bridge.py`、记录读取 `read_transcript.py`、macOS 前台终端启动 `launch_cli.py` / `open_cli.applescript`、`test_bridge.py`、`test_read_transcript.py`），以及 `sidecar.template.json`、`transport/install.py`。
  - **包内安装与离线校验**：`packages/codex/install.py`（预览/独立安装 Skill ）、`packages/codex/check.py`（离线校验安装预览、重复安装、冲突保护与 MCP 握手/回执匹配）。
- **Gemini 工作流（[packages/gemini](../packages/gemini/README.md)）**：
  - **规则**：`rules/gemini-codex-workflow.md`（常驻规则，同步至 `~/.gemini/config/rules/gemini-codex-workflow.md`）。
  - **工作流 Skill、模板与流程图**：`skills/gemini-codex-workflow/SKILL.md`，`references/` 下的 `routing.md`（协作入口与 cmux 细则）、`orca.md`（Orca 内部终端分屏与权限参数）、`templates.md`（通用交接字段与模板 A–F：大方案独立拟案、交互与文案审稿、独立后端派活/返工、合并前两级审查、双方案合并结论、桌面 GUI / 网页 / 生图 / 调研派单），以及 `resources/gemini-lead-flow.{dot,png}`。
  - **桥接配套 Skills**：`skills/codex-app-bridge/SKILL.md`（指导 Antigravity 通过 `team_codex_desktop` 向 Codex 桌面可见派单并在 `NO_SERVICE` 时按授权恢复监听）、`skills/codex-bridge/`（`SKILL.md` + 无头 CLI 后台 `scripts/server.py` + `scripts/test_bridge.py`）。
  - **包内入口**：`packages/gemini/install.py`（委托仓库根 `sync.py sync --target antigravity`）。

- **Claude 工作流（[claude-team-workflow](../packages/claude/skills/claude-team-workflow/SKILL.md)）**：cmux / macOS `Terminal.app` 三端可见派单、独立拟案、逐任务回执和集成验收；包括 GPT Computer Use 能力说明与桌面入口边界。

### 安装状态与运行状态的区别

- **安装状态（`sync.py status`）**：只验证本机文件、加载提示与 MCP / Sidecar 注册是否就位，保留旧注册与自定义配置，发现冲突单独提示；**安装绝不自动重启应用或开启本地调试监听**。
- **运行状态（实际协作时）**：安装或更新后请**重开客户端会话**（新增桌面 MCP / Sidecar 时重开对应桌面应用）以读入新注册；实际发起跨端自动派单还依赖通道就绪、同一项目目录已获信任与登录状态正常。
- **本机实测原则**：同事请按自己电脑的实际入口完成安装并跑通试单，遇到环境差异或报错按实际日志定位修复，不预先假定所有机器环境已天然通过。

---

## 2. 默认分工、型号与强制闭环

沿用 [team-workflow](../skills/team-workflow/SKILL.md)。三端均可独立主控，从实际客户端、宿主、工具与权限判断能否自行完成，并单独核对底层模型。以下专长用于评估分工收益。

- **Gemini**：默认协助对话使用 **Gemini 4 Neon · Extra High（Neon EH）**，优先负责设计、前端交互设计（后续由主控按模块协调集成）、创意与思路发散、写作与文案。
- **GPT / Codex**：沿用当前 GPT 对话配置，优先负责后端实现与相应测试、代码审查、独立复核、合并代码与解决冲突。
- **Claude Code**：沿用当前或用户指定的模型，负责独立判断、方案比较、分工协调与集成验收。技术证据和交互方案分别有明确的分工收益时，可在已验证的入口派单并收齐必要回执。
- **型号核对与防静默替换**：走当前获授权的原生入口沿用已选模型并核对真实会话型号；若桥接默认与 Neon EH 不符，须使用同一入口支持的明确选型对齐，无法对齐或入口不可用时如实报告卡点，**严禁默默更换模型**。
- **验收闭环**：主控须核对影响与依赖、安排实施、逐行审查实际差异、从真实业务入口验证并在修复后复验。有明确要求或明显价值时请未参与改动的会话独立复核。必要复核受阻时标为「待完成」。

---

## 3. 入口实操对照

### 3.1 总览表

| 入口 | 本仓库安装内容 | 目标机自备内容 | 同事从哪里发需求 | 主控在哪里开对端 | 逐级回报方式 |
| --- | --- | --- | --- | --- | --- |
| **Orca 工作区** | `codex` / `antigravity` 各自的共享 Skills（`team-workflow`、`implementation-verification-loop`）、`packages/codex`/`packages/gemini`规则与工作流 Skills（含各自 `orca.md` 原生指引） | Orca 应用；已安装并登录的 `codex` 与 `agy` CLI | Orca 打开业务项目工作区，在终端运行 `codex` 或 `agy`（或 Orca Chat） | 同一 Orca 工作区通过原生右侧分屏与编排启动另一端 CLI | 按 Orca 原任务标识收回改动、测试与验证证据，每层验收后逐级上报 |
| **cmux 工作区（macOS）** | 可用客户端的共享及专属 Skills、派单管理器、Shell 集成、`codex-cmux` / `agy-cmux` / `claude-cmux` 和 `team_cmux` MCP | macOS；cmux；已安装并登录的 `codex`、`agy`、`claude` 至少两个 | cmux 中进入业务项目，运行任一已配置客户端 | `team_cmux.dispatch` 在同工作区右侧开可见标签，目标为任一可用客户端 | 每项独立任务 ID，`read_task` 核对 `done` 与回执正文，逐层验收 |
| **独立桌面应用（macOS）** | 两端共享 Skills、`packages/codex`与 `packages/gemini`规则/Skills（含 `codex-app-bridge`、`gemini-read-write` 等）、`~/.local/share/codex-gemini-config/desktop/`、`team_gemini_desktop`、`team_codex_desktop`、Antigravity Sidecar `codex-conversation-bridge` | macOS；Codex 与 Antigravity 桌面应用（并登录）、可用 Codex CLI 与 Node.js 22+（PATH 或 Codex 应用自带） | 任一桌面应用打开业务项目的同一本地绝对目录直接对话 | 通过已注册的团队桌面桥在对端同项目下新建前台可见会话 | 按目录、会话与任务／`dispatchId` 回执回收正文、差异与证据，主控核对后统一交付 |
| **macOS 普通 `Terminal.app` 源 CLI** | 可用三端的共享及专属 Skills、加载提示与 `scripts/terminal.py` | macOS `Terminal.app`；已安装并登录的目标 CLI | 进入业务项目，运行 `codex`、`agy` 或 `claude` | 同一真实 `cwd` 调用 `dispatch --target codex/agy/claude --prompt "任务正文"`，只读加 `--read-only`；可写目录信任按客户端支持情况办理 | 同源同目录用 `read --task ID` 收执，遇 `awaiting_input` 在接单窗口完成信任确认 |
| **其他系统／非 `Terminal.app` 普通终端 CLI** | 对应客户端的共享 Skills、`packages/codex`或 `packages/gemini`规则/Skills 与加载提示（Windows / Linux 等其他系统默认同步此项） | 已安装并登录的 `codex` 或 `agy` CLI | 系统终端 `cd` 到业务项目目录，直接运行 `codex` 或 `agy` | **不冒充 `Terminal.app` / Orca / `cmux`**；需协作或复核时由另一已授权会话或其余可用入口承接 | 人工或经其他已授权入口交回改动差异与真实入口验收证据 |

### 3.2 终端与宿主运行时细节

1. **Orca 工作区**
   - 主控核对当前确处于 Orca 工作区后，按 Orca 原生编排指引在同一工作区右侧分屏拉起另一端 CLI 并收回执；接单方可按授权继续拆出有独立交付物的子任务，验收后逐级上报。
   - 定位、目录信任、型号对齐或启动受阻时，保留原任务并报告真实原因，先推进不依赖该阻塞的工作。
2. **cmux 工作区（macOS）**
   - 日常直接 `cd` 到业务项目运行 `codex`、`agy` 或 `claude`；优先通过 `team_cmux` 的 `dispatch`（只读任务设 `read_only`）在当前窗格右侧开启可见接单标签，通过 `read_task` 按任务 ID 核对完成回执，必要时用 `list_sessions` 检查已派会话。
   - 安装器为 Zsh 和 Bash 的 cmux 终端保留当前标签坐标。同步后新开一个终端标签即可。其他 Shell 可用下行所列配套启动器。
   - 若 MCP 未继承当前标签坐标，可在同一 cmux 会话的本地终端用 `python3 ~/.local/share/codex-gemini-config/cmux/manager.py check` 核对入口，再按同一脚本的 `dispatch` / `read` / `list` 办理；两条路径仍无法核验窗口或标签状态时，保留原任务并用 `~/.local/share/codex-gemini-config/cmux/` 下的 `codex-cmux`、`agy-cmux` 或 `claude-cmux` 排障。
   - 右侧接单标签首次进入新目录若提示登录或信任目录，确认后回原会话继续查询同一任务 ID；核验失败则保留原任务并报告原因。
3. **普通系统终端 CLI**
   - 直接 `cd` 到业务项目运行 `codex`、`agy` 或 `claude`，自动加载 `team-workflow` Skill 与加载提示，专长分工按各端工作流办理。
   - **macOS 普通 `Terminal.app` 源 CLI**：在项目真实 `cwd` 下运行 `python3 "<当前客户端已安装的 team-workflow 路径>/scripts/terminal.py" dispatch --target agy --prompt "任务正文"`（目标也可选 `codex` 或 `claude`），于独立系统终端窗口开启另一端。只读单加 `--read-only`（真实只读沙箱隔离，`codex` 为 `--sandbox read-only`、`agy` 为 `--sandbox --mode plan`，Claude 使用计划模式及只读工具，并透传 `TEAM_TERMINAL_READ_ONLY=1`；源会话实际受限时仅允许 `--read-only`，不擅自提权）；仅对已获本单当前目录授权的可写任务加 `--trust-project`（只信任本单 `cwd`，禁止与 `--read-only` 同用，且须由目标客户端支持）。必须在**同源 `Terminal.app` 会话与同一项目 `cwd`** 运行 `read --task ID` 收回执；遇到 `awaiting_input` 时提示用户在对端窗口确认信任后继续 `read` 原任务（不冒充 Orca/cmux 分屏或右侧标签）。
   - **其他系统或非 `Terminal.app` 终端**：不得冒充 macOS `Terminal.app`、Orca 或 `cmux`；不具备可用跨端入口时保持单端执行上限并如实说明阻塞。

---

## 4. 独立桌面应用双向桥接说明（`--target desktop`）

macOS 上启用协作并确认本轮实际入口后，`python3 sync.py sync --target auto`（或显式 `--target desktop`）会同步桌面桥到 `~/.local/share/codex-gemini-config/desktop/` 并注册适用的路径。派给 Codex 桌面需要该应用和 Node.js 22+，派给 Antigravity 桌面需要该应用和 Sidecar。由 Codex 发起 Antigravity 桌面任务时，还需要可运行的 Codex CLI 以注册 MCP。旧注册与自定义文件默认保留，存在差异时单独提示冲突。安装完成后重开涉及的客户端会话或应用以加载新注册。

### 4.1 正向：Codex 桌面应用（主控）→ Antigravity（Gemini 协助）

- **安装状态（`sync.py status --target desktop` 核验）**：
  - 发起端注册 MCP **`team_gemini_desktop`**。选定 Antigravity 桌面和 Claude Code CLI 时，Claude 也可通过这条桥派单并收回执。
  - Antigravity 侧注册并启用 Sidecar **`codex-conversation-bridge`**（位于 `~/.gemini/config/sidecars/codex-conversation-bridge/sidecar.json` 并在 `~/.gemini/config/config.json` 启用）。
- **运行时工具与核对流程**：
  1. 确认两端已打开同一业务仓库的本地绝对目录；
  2. 调用 `team_gemini_desktop` 的 `submit_task`（传入同一真实绝对目录、任务标题及带边界的正文），取得 `conversation_id`、`task_id` 与核实后的 `project_id` 作为接收回执；
  3. 调用 `read_result` 按同一目录、会话 ID 与任务 ID 读取状态，仅当该轮已结束且收到对应任务的完整正文时视作回收完成；
  4. **Gemini 型号核对**：确认协助会话实际型号为 **Neon EH**；若桥接默认不符须用同一入口支持的明确选型对齐，无法对齐则如实报告卡点，严禁默默换模。
- **未就绪处理**：
  - 若 Sidecar 未加载、Antigravity 未打开、项目未注册或存在多义匹配，先核对已有会话记录排除重复派单，再提醒重开 Antigravity 加载 Sidecar 或打开对应目录；仍受阻时保留原任务并推进可独立完成的工作。

### 4.2 反向：Antigravity（Gemini 主控）→ Codex 桌面应用

- **安装状态（`sync.py status --target desktop` 核验）**：
  - 发起端注册 MCP **`team_codex_desktop`**（指向 `~/.local/share/codex-gemini-config/desktop/gemini-to-codex/server.mjs`）。选定 Codex 桌面和 Claude Code CLI 时，Claude 也可通过这条桥派单并收回执。
  - 同目录随附显式回环启动脚本 `launch-codex.mjs`。**安装器不会自动重启 Codex，也不会自动开启本地调试监听。**
- **运行时工具与核对流程**：
  1. 先调用 `codex_desktop_status` 只读检测 Codex 桌面桥接服务与主窗口是否就绪；
  2. 调用 `codex_resolve_project` 核对当前业务仓库的真实绝对目录在 Codex 中的唯一匹配（必要时用 `codex_threads` 查看该项目可见会话）；若目录未打开或属于多个项目，**立刻停止派单并报告，严禁猜测或跨项目发送**；
  3. 调用 `codex_new` 在核对过的项目中新建前台可见会话并获取 `dispatchId`（续聊使用 `codex_send` 并核对 `threadId` 归属同一目录）；
  4. 调用 `codex_result` 关联同一实际目录与 `dispatchId` 读取本轮回执，未完成时继续查询同一 `dispatchId`，拿到结果后由主控核对实际代码差异与验证证据。
- **本机监听未启动时的显式启动步骤**：
  1. 先提醒用户**保存未提交草稿，并手动退出 Codex 桌面应用**；
  2. 在独立于 Codex 桌面应用的 macOS「终端」或 cmux 中运行以下命令。Codex 自己发起的执行可能随应用退出而中断，独立终端可以继续启动并保留输出（`node` 使用 `python3 sync.py detect` 已找到的 Node.js 22+ 可执行文件）：
     ```sh
     node ~/.local/share/codex-gemini-config/desktop/gemini-to-codex/launch-codex.mjs --enable-loopback
     ```
  3. 安全约束：该脚本**只在回环接口（`127.0.0.1`）监听**，且**不会终止已经在运行的 Codex 进程**（若检测到仍在运行会报错提醒先手动退出）；
  4. 启动就绪后，重新打开并核对当前业务仓库的真实绝对目录与主窗口（`codex_desktop_status` + `codex_resolve_project`），确认匹配后再继续原派单。若仍受阻或桥接未启用，检查 Antigravity 的 MCP 注册与会话重开状态，保留原任务并先推进独立工作。

---

### 4.3 Computer Use 能力与派单通道

- **Claude 的登录态浏览器补位**：工作区选择 Codex 桌面时直接走 `team_codex_desktop`。选择 Codex CLI 时，若 CLI 能接入已授权的系统 Chrome 且回传本轮页面证据，直接采用。CLI 回报权限或浏览器主机受阻后，确认桌面已获授权即可同轮切换，按同项目目录派单，并沿 `dispatchId` 收回实际页面回执。

- **桌面能访问 Chrome，cmux 里的 Codex CLI 不能访问**：分别核对两个会话。若 CLI 报 Computer Use 未批准，且 Playwright 调用报 `approval policy is never`，想要立即完成任务时用已验证的桌面会话读页面。若业务确实要求由 CLI 读取已登录的 Chrome，单独启动仍保留只读沙箱、允许请求人工审批的交互会话，在 Playwright MCP 和对应 Chrome 配置中完成扩展连接。等用户批准实际连接请求，再从已登录页面复测。
- **需要 Antigravity 自动派到 Codex 桌面**：按 4.2 启用本机回环桥后核对同目录的项目匹配和派单回执。这里只恢复桌面派单能力，Chrome 能力仍由接单的桌面会话实际验证。

GPT / Codex 桌面会话若实际加载 Computer Use（CUA）工具，可以查看屏幕、操作本机 GUI、复用用户电脑系统已登录浏览器，并仅在用户明确授权且对象可核对时通过飞书等客户端发送文件（核对内容／文件版本、准确账号／收件人与结果；无授权或对象有歧义时只推进准备、不得猜账号；仅用必要账号标识、不索要凭据）。凡涉及用户个人账号／登录态的网页（如 GitLab、飞书、企业后台等）或本机桌面应用，**必须复用电脑系统已登录浏览器／应用，严禁退回 Antigravity 内置隔离浏览器的缓存账号让用户重新登录**（Antigravity 内置浏览器仅用于本地 `localhost` 预览、公开免登录页面，或**用户主动明确要求使用 Antigravity 内置浏览器的场景，且该例外不得绕过用户明确要求走系统登录态／本机应用的指令**）。Gemini 与 Claude 的工作流均应主动识别这类桌面执行任务；接单方先核对实际工具、目标窗口和登录身份，CLI 不自动继承桌面工具。

`9229` 未监听或 `NO_SERVICE` 仅是当前通道状态，不能据此判定 GPT 没有电脑控制能力。发送前已确认桥不可用标为**「未送达」**；调用 `codex_new` / `codex_send` 后若断线、超时或回执丢失，标为**「送达未确认」**，先按原 `dispatchId` 或以原项目／会话及 `[team-desktop-dispatch:<id>]` 标记查证，仅在确认为未送达且通道恢复后重试，查证不了则保留交接且不重复发单。当前 Codex 桌面会话已收到任务且有工具时直接执行，无需向自己桥接；其他主控须经已核验且已授权的入口实际投递。Claude CLI 与 Codex 桌面均为本轮选定入口时注册 `team_codex_desktop`。无可用入口时保留交接单并报告阻塞，不用无头 CLI 冒充桌面操作。

交接单至少包含目标应用、文件绝对路径与版本、准确收件人／会话、已有发送授权，以及发送后文件名与成功状态等验收证据。已有明确授权不重复询问，对象不唯一或关键参数缺失时先澄清；恢复监听仍须遵守保存草稿和重启授权要求。

---

## 5. 在具体业务项目中补充仓库级规则（可选通用最短模板）

`sync.py` 已在用户级为 Codex、Antigravity 与 Claude Code 安装了指向 `team-workflow` 的独立加载提示（保留用户既有配置）。如果团队希望在某个业务仓库内也显式写明协作口径，可在该项目根目录的 `AGENTS.md`（Codex 读取）、`GEMINI.md`（Antigravity / `agy` 读取）与 `CLAUDE.md`（Claude Code 读取）末尾追加以下最短片段，保留项目原有业务规则：

```markdown
## 多模型协作约定

- 本项目所有实际改动均遵循已安装的 `team-workflow` Skill。
- 收到需求的会话担任本轮主控（用户明确指定时覆盖默认分工）：Gemini 协助对话默认使用 `Gemini 4 Neon · Extra High（Neon EH）`，优先负责设计、前端交互设计（由主控按模块协调集成）、创意与思路发散、写作与文案；GPT/Codex 沿用当前配置，优先负责后端实现与相应测试、代码审查、独立复核、合并代码与解决冲突；Claude Code 沿用当前配置，负责独立判断、分工协调与集成验收。
- 跨端派单仅走当前已获授权的原生入口（Orca、已核验的 cmux、macOS `Terminal.app` 下的 `team-workflow/scripts/terminal.py` 或桌面双向桥接），发送前先核对同一项目真实绝对目录与会话型号；其他宿主不得冒充，入口不可用或型号无法对齐时如实报告卡点，严禁默默换模。
- 交付前审查实际差异、从真实入口验收并修复复验。用户或项目明确要求，或独立证据能解决明显风险时，请未参与相应改动的另一会话复核。必要复核受阻须标为「待完成」。
```

---

## 6. 多端共用短派单模板与回执模板

三端在各自受支持入口的派单共用以下精简结构，发送前替换尖括号内容。

### 6.1 短派单模板

```text
【任务类型】实施 / 设计与交互 / 只读独立复核
【所属项目】<本地业务仓库绝对路径>
【目标与现状】<一句话业务目标，以及相关文件、接口或页面线索>
【交付物】<明确要产出的设计、代码改动、测试结果或审查结论>
【读写范围】
- 允许修改：<精确文件或目录；只读复核写「禁止修改任何文件」>
- 禁止触碰：<无关模块、其他会话正在改的路径；未授权不装依赖、不提交、不推送>
【验收条件】<可验证的行为、边界状态、需通过的检查或测试命令>
【协作与型号边界】沿用已核对入口与目标型号（Gemini 协助对齐 Neon EH，GPT 沿用当前配置）；遇权限受限、事实缺失、型号不符或通道阻塞时立即停止并如实报告，不擅自猜测或换模。如需按授权继续拆分有独立交付物的子任务，须先自验再向上游汇报。
```

### 6.2 短回执模板

```text
【对应任务】<任务标题或任务 ID / dispatchId>
【结论状态】已完成 / 部分完成（含阻塞） / 独立复核通过 / 独立复核需修正
【实际产出与差异】<新增或修改的文件清单与逐项说明；只读复核列通过项与需修正项（写清位置与触发路径）>
【验证证据】<实际运行的命令与关键输出、真实入口操作结果或页面/接口核对证据>
【未验证与风险】<未覆盖场景、剩余限制或阻塞原因；无则填「无」>
```

---

## 7. 协作验收清单

主控在最终向用户交付前，按以下清单逐项核对：

- [ ] **入口与范围核对**：已核对同一项目真实绝对目录无多义，无重复派单或撞文件；已确认真实会话型号（Gemini 协助对齐 Neon EH，GPT 沿用当前配置），未静默换模。
- [ ] **实际差异审查**：已逐行审查所有改动文件差异，无越界修改或漏改同类调用处；前端交互产出已由主控按模块完成集成并与接口契约一致。
- [ ] **真实入口本地验收**：已从真实业务入口验证主路径与关键异常/边界态，发现问题已修复并重新复验，留有可追溯的命令输出或实测证据。
- [ ] **必要时由另一会话独立复核**：复核方对照原始需求、验收条件与实际产物给出结论，需修正项完成修复与复验。必要复核受阻时标为「待完成」。
- [ ] **授权与统一交付**：所有操作在既有授权范围内（未擅自重启应用、删数据、提交或推送），由本轮主控统一汇报结果、验证证据与剩余限制。
