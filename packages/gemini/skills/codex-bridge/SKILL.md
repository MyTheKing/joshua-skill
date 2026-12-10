---
name: codex-bridge
description: 用户明确选择无头 Codex CLI 协作时运行本地后台任务，或读取指定本机会话的公开消息。
---

# Codex 后台任务与公开会话读取

桌面可见协作见同级 [codex-app-bridge](../codex-app-bridge/SKILL.md)。在 Orca 或 cmux 中使用当前工作区的原生协作入口；在 macOS 普通 `Terminal.app` 源 CLI 中使用共享 `team-workflow` 的 `scripts/terminal.py` 在独立系统终端窗口协作。用户明确要求后台执行时，此 Skill 提供独立 Python 服务。需要已登录的 Codex CLI。

在本 Skill 目录使用 `python3 scripts/server.py call <工具名> '<JSON参数>'`，或将同一脚本作为 stdio MCP 运行。CLI 示例：

```sh
python3 scripts/server.py call codex_new '{"project":"/absolute/project","mode":"review","message":"检查本次修改及测试，返回具体文件与问题。"}'
```

`plan` 与 `review` 使用只读沙盒。`edit` 使用工作区写入。省略模型与推理档位参数时使用该 CLI 的配置。凭运行返回的 ID 通过 `codex_result` 查看结果，需要续聊时使用 `codex_send`。目标会话正在执行时先查原任务。

`codex_read_session` 可按已核对的本地会话 ID 读取公开消息。确认会话和目录归属后再读取。桌面派单的实际结果使用 `team_codex_desktop.codex_result` 按原派单 ID 查询。

## `codex-bridge` 工具清单

| 工具 | 参数与用途 |
| --- | --- |
| `codex_resolve_project` | `directory`（必填绝对路径）。检查该工具使用的本地索引。桌面发送前以 team_codex_desktop 的项目核对为准。 |
| `codex_read_session` | 可选 `sessionId`、`title`、`project`、`limit`（1–100）、`listOnly`。只读查本机 Codex 会话索引与可见对话正文。 |
| `codex_new` | `message`、`project`；可选 `mode`（`review`/`plan`/`edit`，默认 `review`）、`name`、`model`、`reasoningEffort`、`timeoutSeconds`、`skipGitRepoCheck`。仅在用户要求无头 CLI 时使用。 |
| `codex_send` | `threadId`、`message`。在上一轮结束后用 `codex exec resume` 续聊无头会话。 |
| `codex_threads` | 可选 `project`。列出无头 bridge 管理的任务状态。 |
| `codex_result` | `threadId`，可选 `waitSeconds`（0–50）。查询无头任务状态、结果、最近工具活动、错误与 usage。 |
| `codex_stop` | `threadId`。优雅取消运行中的无头任务。 |


### 免安装 CLI Fallback（当前会话立即可用）
未注册或尚未重载 MCP 时，可直接通过本技能目录的 `scripts/server.py` 调用（所有参数与返回值和 MCP 完全一致）：

```bash
python3 scripts/server.py call codex_resolve_project '{"directory": "/absolute/path/to/project"}'
python3 scripts/server.py call codex_read_session '{"listOnly": true, "limit": 10}'
```

包含换行或引号的长 prompt 请先写入 JSON 文件，通过 stdin 传入（不要拼接到命令行）：

```bash
python3 scripts/server.py call codex_new < /absolute/path/to/task-arguments.json
```

### 按需注册后台工具

需要用 MCP 调用后台服务时，在本 Skill 目录运行 `python3 scripts/install.py`，重开 Antigravity 会话。加 `--dry-run` 可预览，`--uninstall` 仅移除该脚本注册的后台服务。桌面端使用团队安装器注册的 team_codex_desktop。

Windows 启动辅助工具为 `python scripts/start_codex_debug.py`。先保存草稿并正常退出目标应用，再运行；它用于本机调试端口准备，不代表桌面桥已能派单。macOS 使用 codex-app-bridge Skill 中的团队启动器。
