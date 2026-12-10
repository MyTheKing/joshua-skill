# Codex、Gemini 与 Claude Code 协作工作流

## 这是什么，能做什么

**核心是三端均可主控、多对多桥接与协同。** Codex、Gemini 和 Claude Code 都可以接收用户需求、担任主控或承接其他会话的派单。谁接到用户需求，谁负责整合和最终验收。一个主控可以同时分派多个独立任务，一个客户端也可以用多个会话接单。接单方在授权范围内可以继续分工，每张任务按原编号将结果交回直接上游。

[Codex 主控流程](packages/codex/README.md) · [Gemini 主控流程](packages/gemini/README.md) · [Claude 工作流与桌面桥](packages/claude/README.md)

- **Gemini**（默认协助 **Gemini 4 Neon · Extra High**）：优先负责设计、前端交互、创意发散与用户文案；遇后端契约／测试／严格复核等判断盲区，或需电脑系统已登录浏览器／本机客户端（执行条件缺 CUA）时优先找 **Codex** 补位，遇多方案权衡与跨模块集成协调时可找 **Claude**。
- **GPT / Codex**（沿用当前配置）：优先负责后端实现与相应测试、代码审查、独立复核、合并代码与解决冲突；遇界面视觉、前端交互、产品文案与创意发散等判断盲区时优先找 **Gemini** 补位，遇多方案比较与复杂模块集成验收时可找 **Claude**。
- **Claude Code**（沿用当前配置）：优先负责主控时的独立判断、多方案比较、契约协调与集成验收（接单时交付独立方案、实现或复核）；遇界面交互与面向用户的文案等判断盲区时优先找 **Gemini** 补位，遇接口契约核验、后端实现、测试实证、严格复核或系统桌面操作（执行条件缺桌面桥／CUA）时优先找 **Codex**。

三端任一主控均适用上述分工并区分模型判断盲区与本轮工具／权限／配额等执行条件，主控始终负责整合与最终验收。

**Computer Use（电脑操作与系统登录态）**：涉及用户个人账号／登录态的网页（如 GitLab、飞书、管理后台等）或本机应用，**必须复用电脑系统已登录浏览器或本机客户端，严禁退回 Antigravity 内置隔离浏览器的缓存账号让用户重登**（内置浏览器仅用于本地开发预览、公开免登录页，或用户主动明确要求使用内置浏览器的场景，且不得绕过走系统登录态的明确要求）。Gemini 与 Claude 的工作流均主动识别发飞书、操控本机软件与电脑已登录后台等桌面任务，具备 CUA 工具的 Codex 桌面会话可按用户明确授权且核对对象后执行。接单方须核对实际工具与登录身份；CLI 不自动继承桌面能力，`NO_SERVICE` 或 `9229` 未监听仅是当前通道状态（发送前确认不可用标为「未送达」；发送后断线／超时／丢回执标为「送达未确认」，须先查回执再决定）。Codex 与 Antigravity 可双向桌面派单。Claude 可从 cmux 或 macOS「终端」派 CLI 任务，登录态浏览器权限受阻时可通过 `team_codex_desktop` 转到 Codex 桌面并收回执。详见[能力与通道边界](docs/collaboration-guide.md#43-computer-use-能力与派单通道)。

## 整体协作架构

Codex 桌面与 CLI、Antigravity 桌面与 agy、Claude Code CLI 都能独立主控。按当前客户端（harness）的工具、授权、登录和连接选路，底层模型单独核对。能做完并验收就自己做，明确有收益才分工。遇实际阻塞时，先查其他已授权入口是否能接手；如果还需某端且状态不明，向用户确认并记录。确认暂不可用时继续独立工作，用户告知入口恢复后重新核验并接续。

三端 CLI 可在已核验的 cmux 或 macOS「终端」中互派。桌面桥支持 Codex 与 Antigravity 双向派单，也支持 Claude CLI 向两个桌面端派单和收回执。Orca 按现有的 Codex 与 Antigravity 原生入口协作。[各宿主的派单方向](docs/collaboration-guide.md#多对多协同与派单方向)

[![Codex、Gemini 与 Claude 三端整体协作流程。主控能自行完成并验收就自己做，遇阻塞或有明确收益时查找已授权协作者，按任务编号收回执，完成实测和必要复核后交付。](docs/dual-lead-flow.png)](docs/dual-lead-flow.png)

*点击图片可放大查看（[流程图源文件](docs/dual-lead-flow.dot)）；完整规范与型号核对细则见 [team-workflow](skills/team-workflow/SKILL.md) 与 [claude-team-workflow](packages/claude/skills/claude-team-workflow/SKILL.md)。*

### 从接单到交付

1. **接单分析与能力判断**：收单方（主控）读取需求与现状，核对影响与依赖、授权边界、验收条件，以及当前协作入口与真实会话型号（Gemini 协助须与 Neon EH 一致，桥接默认不符时使用同一入口明确选型对齐，不得默默换模）；随后按 [team-workflow](skills/team-workflow/SKILL.md) 判断自身擅长与判断盲区、核对真实候选会话的优势及本轮工具／权限／配额／入口条件，遇关键取舍或缺少授权时仅暂停依赖步骤向用户确认。
2. **按需分工与补位**：自做能验收的部分。协作有明确收益时，列清**项目、交付物、写入范围和验收条件**后派单。实际受阻时，先查能补位的已授权客户端或入口。
3. **接单执行与逐级回执**：接单方独立判断并在授权范围内完成本单，必要时可按授权继续派发有独立交付物的子任务；每层验收后按原派单逐级回执（交付物、实际改动与验证证据）。
4. **验证与交付**：主控核对差异，从真实入口验证并修复复验。按用户、项目明确要求和风险安排独立复核；必要复核受阻时记录待完成和恢复条件。

### 协作规则、客户端与桥接

- **本仓库随包发布与安装（`sync.py sync --target auto`）**：
  - **共享核心 Skills 与加载提示**：三个客户端共享 `team-workflow`（含 macOS `Terminal.app` 源 CLI 跨端协作脚本 `scripts/terminal.py`）与 `implementation-verification-loop` Skill，以及各自独立的加载提示（保留用户既有规则，零个人路径）。
  - **Codex 工作流（`packages/codex`）**：包含规则片段（`rules/codex-AGENTS.snippet.md` 与跨端同步给 Antigravity 的 `rules/gemini-helper.snippet.md`）、`codex-gemini-workflow` Skill（含 `constraints.md`、`design-handoff.md`、`gemini-capabilities.md`、`orca.md`、`routing.md` 五份参考与 `scripts/server.py` stdio MCP）、独立预览/校验脚本（`install.py`、`check.py`），以及 `transport/` 配套（`gemini-read-write` Skill、Sidecar 桥 `bridge.py`、记录读取 `read_transcript.py`、macOS 终端启动 `launch_cli.py` / `open_cli.applescript`、`sidecar.template.json`、`transport/install.py` 与离线测试 `test_bridge.py` / `test_read_transcript.py`）。
  - **Gemini 工作流（`packages/gemini`）**：包含常驻规则 `rules/gemini-codex-workflow.md`、`gemini-codex-workflow` Skill（含 `routing.md`、`orca.md`、`templates.md` 模板 A–F 与 `resources/gemini-lead-flow.{dot,png}` 流程图）、`codex-app-bridge` Skill（对接 `team_codex_desktop` 桌面可见派单）、`codex-bridge` Skill（无头 CLI 后台 `scripts/server.py` 与离线单测 `scripts/test_bridge.py`），以及包内快捷安装脚本 `install.py`。
  - **Claude 工作流（`packages/claude`）**提供 `claude-team-workflow` 和 [桌面 MCP 配置模板](packages/claude/desktop-mcp.template.json)。安装器填入本机可执行文件与桥接路径，将所选接单端合并到 Claude 的用户级 `.claude.json`。两端共用的桥接程序在 [desktop/bundle](desktop/bundle/)。
  - **原生协作与桥接增强**：完整保留 `team-workflow` 统一验收规范、双端原生 Orca 分屏/编排指引（`orca.md`）、macOS `cmux` 派单组件（`cmux/`：`team_cmux` MCP、`manager.py`、`shell.sh` 与 `codex-cmux` / `agy-cmux` / `claude-cmux` 启动器）以及 macOS 桌面双向桥（`desktop/bundle/`：`team_gemini_desktop` + Antigravity Sidecar `codex-conversation-bridge`、`team_codex_desktop` + `launch-codex.mjs --enable-loopback`）。不打包通用业务 Skill。
- **目标机自备与登录**：Codex 应用 / `codex`、Antigravity 应用 / `agy`、Claude Code（及按需选用的 Orca、macOS cmux）与账号登录仍由同事自行准备。
- **安装与运行分离**：安装只同步文件与注册，绝不自动重启应用或开启本地调试监听；装完后重开客户端会话即可加载新配置，按实际入口实测并按实测报错排障。

完整入口拆解、桌面桥接校验、项目级补充模板与派单／回执模板见 [协作与发布进阶手册](docs/collaboration-guide.md)。

### 任务从哪里发出

- **Orca 工作区**：通过 Orca 原生右侧分屏与编排向另一端派单并收回执。
- **cmux 工作区（macOS）** 用 `team_cmux.dispatch` 为每份派单打开一个可见接单标签，在同一工作区按任务 ID 收回执。目标可选本机可用的 `codex`、`agy`、`claude`。
- **独立桌面应用（Codex / Antigravity）**：通过随仓库安装的桌面双向桥接（`team_gemini_desktop` / `team_codex_desktop`），核对同一本地项目目录后派单并收回执。
- **苹果自带「终端」（macOS）** 在「终端」里 `cd` 到业务项目目录并运行 `codex`、`agy` 或 `claude`。每份派单在独立窗口工作，按任务 ID 向发起会话回传结果。

### 各端担任主控时怎么分工

> 给后台报名列表加上状态筛选和 CSV 导出，导出记录要与当前筛选一致。

#### Codex 主控

[![Codex 主控协作流程：Codex 接单分析并按需派给 Gemini，会合验证并经另一会话独立复核后统一交付（点击查看大图）](docs/codex-lead-flow.png)](docs/codex-lead-flow.png)

*点击图片可放大查看（[流程图源文件](docs/codex-lead-flow.dot)）。*

Codex 核对现有列表与接口后，将筛选与导出交互设计派给 Gemini（Neon EH），自己实现查询过滤、导出接口与测试。收回 Gemini 的交互方案与改动回执后，Codex 协调集成、审差异并在本地入口验证筛选与导出一致，再由未参与相应改动的另一会话独立复核，通过后统一交付。

#### Gemini 主控

[![Gemini 主控协作流程：Gemini 接单分析并按需派给 Codex，会合验证并经另一会话独立复核后统一交付（点击查看大图）](docs/gemini-lead-flow.png)](docs/gemini-lead-flow.png)

*点击图片可放大查看（[流程图源文件](docs/gemini-lead-flow.dot)）。*

Gemini 核对页面与接口现状后，主导筛选与导出交互设计，同时将按筛选条件导出 CSV 的接口与测试派给 Codex。收回 Codex 的接口变更、测试结果与回执后，Gemini 协调前后端集成并在本地入口实测一致，再由未参与相应改动的另一会话独立复核，修正复验通过后统一交付。

#### Claude 主控

Claude 可请 Gemini 独立拟定交互方案，请 Codex 核对现有筛选与导出契约，再对照自己的方案和证据给出取舍。需要用户决定导出范围或权限时，请用户拍板。实现阶段按独立任务分工，例如 Gemini 负责筛选交互与文案，Codex 负责按同一条件导出的接口与测试，Claude 负责集成和实测。最后让未参与相应改动的会话独立复核，修正后再交付。

在已核验的 cmux 会话里，工作流要求 Claude 按独立产物决定用哪一端。复杂任务同时需要技术证据和用户体验方案时，应由它自己并行派单并在首次交付前收齐两份完整回执。Claude 子代理仍可按边界提供本端的独立核对或第三视角。各接单方独立判断、核验和回报，确有阻塞的任务标为待完成。

本机一次成功运行的证据与未覆盖项见[Claude 自主分派复测](docs/claude-autonomous-routing-retest.md)。cmux 回执读取窗口为最后 1,000 行，已覆盖 280 行回执回归；更长结果不保证完整回收。

[![Claude 主控流程。并行独立拟案，由 Claude 比较方案并协调实现，逐项收回执、集成实测与独立复核。](docs/claude-lead-flow.png)](docs/claude-lead-flow.png)

*点击图片可放大查看。[流程图源文件](docs/claude-lead-flow.dot)*

图中角色为分工示例。主控也可以同时派给同一个客户端的多个会话，每项写清交付物、允许写入的范围和验收条件。接单方再派子任务时，先验收子任务，再把本单回报给直接上游。需要执行合并或发布时，按项目流程和本轮授权推进。

---

## 怎么安装

前提条件：本机已安装 **Git**、**Python 3.9 及以上版本**（Windows 可用 `py -3` 替代 `python3`），已自行下载并登录要使用的客户端/宿主（Codex、Antigravity、Claude Code 及可选的 Orca / macOS cmux），并有本仓库的访问权限。

### 1. 克隆仓库

```sh
git clone https://github.com/MyTheKing/joshua-skill.git
```

使用 SSH 时，可从 GitHub 仓库的「Code」菜单复制 SSH 克隆地址。

### 2. 初始化并确认实际客户端

用支持本机命令的 AI 客户端打开配置仓库，运行 `python3 sync.py detect` 查看本机入口和缺少的依赖。Codex 桌面、Codex CLI、Antigravity 桌面、`agy`、Claude Code CLI 各自选择。软件已安装只表示系统检测到该入口。

如果当前只要初始化，按实际用法记录工作区。例如，这台机器用 Codex 桌面、Claude Code CLI 和 Antigravity 桌面：

```sh
python3 sync.py init --workspace /absolute/path/to/project \
  --harness codex-desktop --harness claude-cli --harness antigravity-desktop
```

初始化结果按解析后的工作区路径保存在 `~/.local/share/codex-gemini-config/collaboration.json`，并返回初始化编号。协作状态为待确认。这一步只写本机记录，不安装 Skills、注册通道或发送测试任务。

每次安装或更新都要重新确认本次使用的入口及是否启用协作。已有设置供用户确认，CLI 使用 cmux、系统「终端」、Orca 或其他宿主时可以一并指定。协作关闭时只安装 Skills 和加载配置，保留既有 MCP 和 Sidecar 注册。执行后可用 `status` 只读检查，再重开需要加载新配置的会话。AI 应按同样流程执行，具体入口见 [AGENTS.md](AGENTS.md)、[GEMINI.md](GEMINI.md) 和 [CLAUDE.md](CLAUDE.md)。

### 安装边界与目标说明

- **`codex` 目标**：Codex 应用与 `codex` CLI 共用同一套 Codex 侧配置（默认写入 `~/.codex`，若设置了 `CODEX_HOME` 则写入其下目录），同步共享的 `team-workflow` 与 `implementation-verification-loop`，以及 `packages/codex` 的 `codex-gemini-workflow`、`gemini-read-write` Skill，并在用户级 `AGENTS.md`（或已有 `AGENTS.override.md`）追加 `team-workflow` 加载提示与 `codex-AGENTS.snippet.md` 独立标记块；保留原有内容并检测本地修改冲突。
- **`antigravity` 目标**：Antigravity 应用与 `agy` CLI 共用同一套 Gemini 侧独立配置（写入 `~/.gemini/config`），同步共享的 `team-workflow` 与 `implementation-verification-loop`，以及 `packages/gemini` 的 `gemini-codex-workflow`、`codex-app-bridge`、`codex-bridge` Skill，同时写入独立 `always_on` 规则 `rules/team-workflow.md`、`rules/gemini-codex-workflow.md` 与来自 `packages/codex` 的 `rules/gemini-helper.md`；保留其他规则并检测本地修改冲突。
- **`claude` 目标**为 Claude Code 安装 `team-workflow`、`implementation-verification-loop` 与 `claude-team-workflow`，在 `~/.claude/CLAUDE.md` 添加加载提示。设置了 `CLAUDE_CONFIG_DIR` 时，使用该目录。在本轮确认范围内同步。
- **`desktop` 目标（仅 macOS，可显式指定）**按所选入口安装适用的桌面桥到 `~/.local/share/codex-gemini-config/desktop/`。派给 Codex 桌面需要该应用和 Node.js 22+。派给 Antigravity 桌面需要该应用和 Sidecar，由 Codex 发起时还需可运行的 Codex CLI 来注册 MCP。Claude CLI 可按所选接单端注册一条或两条桌面桥。安装保留既有注册与用户配置，单独报告冲突。桌面应用重启和开启本地调试监听均由用户另行授权。
- **`cmux` 目标（仅 macOS，可与 `desktop` 同时安装）**要求可用的 `cmux` CLI，以及 `codex`、`agy` 和 `claude` 中至少两个。派单管理器与启动器位于 `~/.local/share/codex-gemini-config/cmux/`，向本轮启用且适用的客户端注册 `team_cmux` MCP。
- **Orca 与其他系统边界** `detect` 会检测本机 Orca 应用，Orca 沿用工作区中所选 CLI 的配置。仓库的 Orca 编排服务于 Codex 和 Antigravity。Claude 的 CLI 跨端派单使用 macOS cmux 或 `Terminal.app`，桌面补位使用 `team_codex_desktop`。

`--target` 指定安装组件，`--harness` 指定实际接单端。即使桌面应用和对应的 CLI 共用配置，仍分别核对这两个入口。工作区选了桌面时，实际派单应到桌面会话。需要换到 CLI 时，先核对该入口是否在用户授权范围内。

### 3. 日常更新与状态检查

在配置仓库目录运行。把示例中的路径替换为你实际要协作的工作区。

```sh
python3 sync.py detect
python3 sync.py sync --target auto --workspace /absolute/path/to/project
python3 sync.py update --target auto --workspace /absolute/path/to/project
python3 sync.py status --target auto
```

`sync` 和 `update` 会询问本轮实际入口和协作开关。非交互方式使用重复的 `--harness` 以及本轮已确认的 `--collaboration enabled|disabled`。如需指定 CLI 宿主，再加 `--cli-host cmux|terminal|orca|other`。

<details>
<summary>手动分目标安装命令、冲突处理与安装路径说明</summary>

在 `joshua-skill` 目录执行以下命令（Windows 用 `py -3` 替换 `python3`）：

| 安装目标 | 首次安装或已自行拉取 | 拉取并更新 | 检查状态 |
| --- | --- | --- | --- |
| 本轮确认的适用配置 | `python3 sync.py sync --target auto` | `python3 sync.py update --target auto` | `python3 sync.py status --target auto` |
| Codex 应用与 `codex` CLI | `python3 sync.py sync --target codex` | `python3 sync.py update --target codex` | `python3 sync.py status --target codex` |
| Antigravity 应用与 `agy` | `python3 sync.py sync --target antigravity` | `python3 sync.py update --target antigravity` | `python3 sync.py status --target antigravity` |
| Claude Code CLI | `python3 sync.py sync --target claude` | `python3 sync.py update --target claude` | `python3 sync.py status --target claude` |
| 桌面双向协作（仅 macOS） | `python3 sync.py sync --target desktop` | `python3 sync.py update --target desktop` | `python3 sync.py status --target desktop` |
| cmux 终端协作（仅 macOS） | `python3 sync.py sync --target cmux` | `python3 sync.py update --target cmux` | `python3 sync.py status --target cmux` |

- **冲突与保留**：遇到同名本机 Skill、手动修改过的规则/桥接文件或已自定义的 MCP / Sidecar 配置时，安装器会保留原内容并单独报告 `conflict`；从团队清单移出的旧 Skill 会保留并显示 `retired (kept)`。
- **文档参考**：[Codex Skills 指南](https://learn.chatgpt.com/docs/build-skills) · [Antigravity Skills 指南](https://antigravity.google/docs/skills/)

</details>

---

## 怎么用

安装完成后，打开**你的业务项目**即可开始使用。不同工作环境的使用方式如下：

### 1. Orca（可选宿主）

[Orca](https://orca.dev/docs) 可独立用于项目工作区和终端协作。

- 只要本机已安装并登录对应的模型 CLI（`codex` 和/或 `agy`）并同步了团队配置，在 Orca 中打开项目工作区，于工作区终端运行 `codex` 或 `agy`（或使用 Orca Chat），会话就会自动沿用所选 CLI 对应的团队配置。
- 两端 CLI 均可用且需要跨端配合时，由当前 Orca 工作区内的主控会话通过 **Orca 原生分屏与编排**向另一端派单，并按原派单收回执。

### 2. cmux（macOS）

在 macOS 上安装 [cmux](https://cmux.com/)、登录要用的客户端并完成配置同步后，在终端 `cd` 到业务项目目录，运行 `codex`、`agy` 或 `claude`，直接说需求即可。例如「并行核对这个需求的界面交互和后端契约，收回两份结果后给我方案」。

同步后在 cmux 新开一个终端标签。安装器已为 Zsh 和 Bash 接入当前标签的识别。

<details>
<summary>cmux 排障与配套启动器入口</summary>

仅当会话无法识别当前 cmux 窗口或标签状态时，可使用安装到 `~/.local/share/codex-gemini-config/cmux/` 的配套启动器排查：

```sh
"$HOME/.local/share/codex-gemini-config/cmux/codex-cmux"
"$HOME/.local/share/codex-gemini-config/cmux/agy-cmux"
"$HOME/.local/share/codex-gemini-config/cmux/claude-cmux"
```

日常运行客户端无需使用上述启动器；更新配置后重开终端会话即可加载最新内容。

</details>

### 3. 独立客户端（桌面应用与普通终端 CLI）

- **桌面应用（Codex 应用 / Antigravity 应用）**：安装后先重开对应桌面应用与会话以读入新注册；在两端打开同一本地业务项目目录后直接发需求即可（正向走 `team_gemini_desktop` + Antigravity Sidecar，反向走 `team_codex_desktop`）。若反向本机监听未启动，先**保存草稿并手动退出 Codex 桌面**，再显式执行：
  ```sh
  node ~/.local/share/codex-gemini-config/desktop/gemini-to-codex/launch-codex.mjs --enable-loopback
  ```
  （`node` 使用 `detect` 已找到的 Node.js 22+ 可执行文件；只在回环接口监听且不会终止已运行的 Codex；启动后重新核对当前业务仓库真实目录。详细工具与排障见 [协作与发布进阶手册](docs/collaboration-guide.md)。）
- **macOS「终端」CLI（`codex` / `agy` / `claude`）** 安装或更新后，新开一个「终端」窗口，`cd` 到业务项目目录并启动客户端，再发需求。每份派单会在独立窗口工作，结果按任务 ID 回到发起会话。新项目首次接入时，按窗口提示确认信任。其他终端或系统可以使用当前客户端的单端流程。

> **按需联调**：用户要求联调时，为本轮生成唯一编号，并从实际使用的客户端发送只读测试。逐条核对工作区、接单端、原任务 ID 和回执；将已通过、受阻与未测试的路径分别报告。初始化和安装默认不发测试任务。

参考入口：[Codex 应用与 CLI](https://github.com/openai/codex) · [Antigravity 应用与终端版](https://antigravity.google/docs/customization-discovery/) · [cmux](https://cmux.com/)（[API](https://cmux.com/docs/api)） · [Orca](https://orca.dev/docs)（[编排文档](https://orca.dev/docs/cli/orchestration)）

## 维护

- [AGENTS.md](AGENTS.md) 与 [GEMINI.md](GEMINI.md) 约定检测、安装、更新和状态检查流程。[sync.py](sync.py) 根据 [skills.json](skills.json) 同步共享和客户端专属 Skills。`desktop` 目标通过 [desktop_setup.py](desktop_setup.py) 安装 [桌面双向桥](desktop/bundle/) 并注册 MCP / Sidecar。`cmux` 目标安装 [派单管理器](cmux/manager.py)、[Shell 集成](cmux/shell.sh) 与配套启动器 [codex-cmux](cmux/codex-cmux)、[agy-cmux](cmux/agy-cmux)、[claude-cmux](cmux/claude-cmux)。
- 三端共用 [团队协作流程（`team-workflow`）](skills/team-workflow/SKILL.md) 与 [实现与验收循环（`implementation-verification-loop`）](skills/implementation-verification-loop/SKILL.md)。Codex 与 Gemini 的桥接细节与模板见 [协作与发布进阶手册](docs/collaboration-guide.md)。
- 提交前运行 `python3 test_sync.py`、`python3 test_cmux_manager.py`、`python3 test_cmux_shell.py`、`python3 test_desktop_setup.py`、`python3 test_desktop_forward.py`、`python3 test_desktop_reverse.py`，以及离线自检（`python3 packages/codex/check.py`、`python3 packages/codex/transport/gemini-read-write/scripts/test_bridge.py`、`python3 packages/codex/transport/gemini-read-write/scripts/test_read_transcript.py`、`python3 packages/gemini/skills/codex-bridge/scripts/test_bridge.py`）。在装有 cmux、`codex` 和 `agy` 的 macOS 上，可用 `python3 test_sync.py --cmux` 在临时用户目录复验实际注册和更新。
