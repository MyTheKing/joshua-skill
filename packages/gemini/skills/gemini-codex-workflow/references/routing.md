# Codex 与 Antigravity 协作入口

直接收到用户任务的会话负责整项任务。接单方独立判断和执行，对自己的子任务可以再次调度对方。它先核验、整合子任务结果，再用原派单回报直接上游。Codex → Antigravity → Codex 和反向都可以。同一个子任务只派给一个会话，除非任务本身要求独立双案或交叉验证。

主控先按 `team-workflow` 判断本端能否完成和验收，能则默认自己做。协作能带来明确收益时，先约清每项交付、契约和写入范围，再按当前实际客户端、宿主和会话能力派单。实际受阻时检查其他已授权入口。

| 发起入口 | 在哪里派单及收回结果 |
| --- | --- |
| **Orca 内部终端** | 工程协作留在当前 Orca 工作区，用 Orca 原生分屏与 Orchestration。起点是 Codex 或 `agy`，按 [Orca 指南](orca.md) 在当前窗格右侧启动对方，按 Task/Dispatch ID 逐级回执。 |
| **cmux 内部终端** | 同一 cmux 工作区内用发布版 `team_cmux` 从当前标签派到右侧，用原任务 ID 收回执。 |
| **macOS 普通 `Terminal.app` 源 CLI** | 在项目真实 `cwd` 下运行 `python3 "<当前客户端已安装的 team-workflow 路径>/scripts/terminal.py" dispatch --target codex --prompt "任务正文"`（反向派 Antigravity 用 `--target agy`）在独立系统终端窗口启动另一端，只读单加 `--read-only`，并在**同源同目录**用 `read --task ID` 收回执；实际受限不擅自提权。 |
| **Codex 桌面 → Antigravity 桌面** | 使用 `team_gemini_desktop` 的 `submit_task` 与 `read_result`。核对同一项目绝对路径，按任务 ID 和会话 ID 回收结果。需续聊时核对项目与原会话，再通过已配置的 Sidecar 投递。 |
| **Antigravity 桌面 → Codex 桌面** | 使用 `team_codex_desktop` 核对本机监听、主窗口和同一项目绝对路径。通过 `codex_new` 或 `codex_send` 派单，用 `codex_result` 按实际目录和派单 ID 收回执。 |

优先服从用户指定的入口。自动判断时以当前真实启动上下文为准，Orca 核对终端句柄或 Chat ID，cmux 核对调用标签，macOS `Terminal.app` 核对真实普通系统终端来源，独立桌面客户端核对其项目和会话。应用已启动、窗口置前、目录相同都不能证明发起入口。Orca 或 cmux 中缺少坐标、审批或回执时保留原任务，按该宿主处理。用户明确指定桌面协作或子任务需要桌面专属能力时才选择桌面桥。

CLI 自动协作按当前真实宿主路由：Orca 与 cmux 保持各自原生路径；当前为 macOS 普通 `Terminal.app` 源 CLI 时，使用已安装 `team-workflow` 的 `scripts/terminal.py` 在独立系统终端窗口派单与按任务 ID 收结果（沿用真实 `cwd`，受限任务遵守权限边界，专长分工与双方一致）；桌面桥保持原样；其他终端或非 macOS 系统不得冒充 `Terminal.app`、Orca 或 `cmux`，不具备可用跨端入口时保留原任务并如实说明。独立桌面客户端根据本客户端会话核对。

同一台机器上，`127.0.0.1:9229` 未监听或 `NO_SERVICE` 仅是当前通道状态，不能推断 Codex 的 Computer Use（CUA）不可用。发送前已确认桥不可用标为**「未送达」**，保留完整交接单并如实报告；调用发送（`codex_new` / `codex_send`）后若断线、超时或回执丢失，标为**「送达未确认」**，先按原 `dispatchId` 或以原项目／会话及 `[team-desktop-dispatch:<id>]` 标记查证，确认为未送达且通道恢复后才可重试，查证不了则保留交接且不重复发单。当前 Codex 会话已收到任务且有工具时可直接执行。Gemini 侧没有可用投递入口时不得假称已执行、不得退回 Antigravity 隔离登录、不得用无头 CLI 冒充桌面工具；有明确恢复方式时按桌面 Skill 与重启授权处理。遇前台自动化被宿主拒绝或本端受限时，按 `team-workflow` 先查其他模型／已授权入口，能独立推进的工作继续，均不可用再报告具体阻塞和最小接手步骤。

## cmux 派单细则

1. 在 cmux 中打开一个新终端标签，进入实际项目目录后直接运行 `codex` 或 `agy`。使用已安装的团队 Skill `team-workflow`。从当前启动目录核对真实标签和项目。
2. 使用 `team_cmux.dispatch` 派单，用当前会话启动时的项目绝对路径作 `cwd`。任务所需的子目录和可写范围放在正文。核对返回的 `placement_verified` 和新标签位置。发单前用 `list_sessions` 核对已有任务。
3. 使用 `team_cmux.read_task` 按本轮任务 ID 收回执。MCP 未继承标签坐标时，从当前 cmux 终端运行 `python3 ~/.local/share/codex-gemini-config/cmux/manager.py check`。核对通过后，用同一脚本的 `dispatch` 与 `read`。入口仍受阻时保留任务，继续独立工作。每层先验收自己收到的结果，再以本层的原任务 ID 回报。

## macOS `Terminal.app` 源 CLI 派单细则

1. 确认当前源 CLI 确实运行在 macOS `Terminal.app`（非 Orca、非 cmux，其他终端或系统不得冒充），保持原有双方一致的专长分工。
2. 在项目真实 `cwd` 下运行：`python3 "<当前客户端已安装的 team-workflow 路径>/scripts/terminal.py" dispatch --target codex --prompt "任务正文"`（反向派 `agy` 用 `--target agy`；Antigravity/`agy` 侧默认路径为 `~/.gemini/config/skills/team-workflow`），在独立系统终端窗口启动另一端并记录返回的任务 ID。
   - **真正的 `--read-only` 与受限边界**：只读任务加 `--read-only`（向对端下发真实只读隔离：`codex` 为 `--sandbox read-only`、`agy` 为 `--sandbox --mode plan` 并透传 `TEAM_TERMINAL_READ_ONLY=1`）。若当前源会话实际受限（如 `TEAM_TERMINAL_READ_ONLY=1`、非完全访问的 `CODEX_PERMISSION_PROFILE` 或断网沙箱），脚本只允许派发 `--read-only` 任务，不得擅自提权。
   - **新项目授权 `--trust-project`**：仅当当前项目目录已获本单授权且任务可写时，才可加 `--trust-project`（只信任本单当前 `cwd`；禁止与 `--read-only` 同用，只读单须在窗口原生确认信任）。
3. **同源同目录 `read` 原任务与 `awaiting_input`**：必须在**发起派单的原 `Terminal.app` 会话与同一项目 `cwd`** 运行 `python3 "<当前客户端已安装的 team-workflow 路径>/scripts/terminal.py" read --task ID` 收回执（跨会话或跨目录将被拒绝）。若返回 `state: "awaiting_input"`（对端窗口正提示信任项目），请用户在对端窗口确认后继续 `read` 原任务；窗口关闭、权限受限或启动失败时，保留原任务并如实报告阻塞，不擅自提权。

## 每层派单

给出本层要交付的成果、上游任务来源、绝对目录、读写边界和验收证据。桌面桥的派单正文要显式说明接单角色和向哪一层回报。接单方只在原授权范围内继续分派可独立交付的子任务。需要追加时先核对原会话、任务状态和送达，避免重复创建。最终由直接承接用户目标的一层对实际改动和测试做统一验收。
