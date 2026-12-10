---
name: gemini-read-write
description: 用户要求让 Gemini 执行任务、使用 Antigravity CLI（agy）、读写 Gemini CLI 或操作 Antigravity 桌面会话时使用。个人账号的前台终端默认用 agy；桌面派单通过本机 Sidecar。
---

# Gemini 会话读写

## 选择入口

- 当前会话在终端内时，先按 `$codex-gemini-workflow` 的协作约束核对终端宿主。Orca 和 cmux 内的自动协作留在当前工作区原生路径；当前为 macOS 普通 `Terminal.app` 源 CLI 的跨端自动派单，按 `$team-workflow` 使用其 `scripts/terminal.py`（`dispatch` / `read`）在独立系统终端窗口协作（其他宿主不得冒充）。下方手动终端脚本（`launch_cli.py` / `open_cli.applescript`）仅用于用户单独明确指定手工打开、恢复或查看特定前台终端会话的任务。
- 使用 CLI 时，个人 Google 账号默认使用 Google Antigravity CLI（`agy`）。旧 `gemini` 只用于用户明确选择并已确认仍受支持的认证方式。收到个人 Code Assist 客户端停用提示时，切换到 `agy`。续聊沿用已确认可用的原客户端和会话。
- 指定 Antigravity 桌面会话，或当前使用桌面且桌面桥接可用时，通过 Sidecar。没有桌面 App 或桥接不可用时，可在已经核对的 Orca 或 cmux 工作区运行 `agy`。桌面派单故障时，先核对原任务未送达，再切换入口。需要安装 CLI 时按用户授权使用官方发行渠道。
- 用户明确指定网页版时走 `gemini.google.com`。桌面和 CLI 均不可用且用户允许网页入口时，可按任务能力使用网页。
- 用户让 Gemini 生成内容时，发出请求后读取并交付本轮实际回复。用户只让你转发消息时，确认发送回执即可。

## CLI 会话（可见终端）

1. 用户单独指定其他终端时，先确认发起方的实际窗口和项目目录。可控制该前台窗口时，在右侧相邻标签启动交互式接单 CLI。续聊复用已核对目录、会话和空闲状态的标签页。需要用户介入时，立即报告实际卡点，只请用户完成最少的一步，例如打开相邻标签并运行 `agy`、反向运行 `codex`，或处理当前登录提示。给出一个可复制的命令或当前需要的操作，用户就绪后继续原任务。若仍无法代发，准备好一段可直接粘贴的完整派单。
2. 两个 CLI 都支持启动时用 `--prompt-interactive` 传入正文作为独立参数。只读分析时，`gemini` 用 `--approval-mode plan`，`agy` 用 `--mode=plan`。恢复已有 `gemini` 会话时，在实际项目目录用 `gemini --list-sessions` 核对目标，再用 `gemini --resume <编号>`；`agy` 用 `--conversation` 加确切 UUID。仅打开会话时省略消息参数，避免重发。
3. 确认所选 CLI 在指定标签页运行，并在该页核对本轮消息和实际回复。仅 Antigravity CLI 会话可用下方 `read_transcript.py --cli` 回读对应 UUID，`agy conversations list --sort age` 可辅助查找。回复归属不清、被截断或等待授权时继续核查。结束时留着标签页，让用户能查看和继续输入。

CLI 发消息或续发必须在用户可见的交互式标签页进行，命令、输出和回复都保留供查看。工具后台的 PTY、`gemini -p`、`agy -p`、后台进程或 Sidecar 都不能替代可见 CLI。后台工具可以查版本、定位会话或读记录。可见终端不可用时说明具体阻塞，保留用户选择的入口。

Antigravity CLI 和 Codex CLI 可共用 `scripts/launch_cli.py` 从指定工作目录启动。将派单原文存为经授权的 UTF-8 文件，使用 `--prompt-file` 传入。在实际新标签页执行，脚本校验前台终端，在 macOS 使用 Terminal.app。用 `codex` 替换 `agy` 可反向操作。已核对的老会话优先在原标签页继续；Codex 原标签页关闭时用 `codex resume --no-alt-screen <会话 UUID>`。

```bash
# 在前台新标签页启动，并把正文作为本轮开场消息
python3 ~/.codex/skills/gemini-read-write/scripts/launch_cli.py agy '/实际项目目录' --prompt-file '/派单正文的绝对路径'

# 读取对应 Antigravity CLI 会话的最新对话
python3 "$HOME/.codex/skills/gemini-read-write/scripts/read_transcript.py" \
  --cli CONVERSATION_UUID --limit 6
```

## 桌面会话（Sidecar）

通过本地记录读取正文，通过 Sidecar 查状态和写入。会话按 UUID 定位。CLI 导入桌面会话会创建副本。

### 读取记录

以下读取命令可在技能目录运行。

```bash
python3 scripts/read_transcript.py CONVERSATION_UUID --limit 20
python3 scripts/read_transcript.py --title '会话标题' --project '项目名' --limit 20
python3 scripts/bridge.py status CONVERSATION_UUID
python3 scripts/bridge.py list --project-id PROJECT_UUID
```

按标题匹配时核对项目和会话 ID。若有同名会话，追加项目或确切 UUID。读取脚本使用 [Antigravity 官方本地记录路径](https://antigravity.google/docs/hooks)，输出用户消息和助手正文。用 `status` 查询实时运行状态。若记录标有 `truncated`、`partial_record`，或记录文件暂不可用，如实说明缺失范围。判断某一轮时，以该条用户消息之后的回复和实时状态为准。

### 发送或新建

从当前任务实际使用的工作目录运行，不要为了发送临时切进其他项目的目录。项目必须唯一绑定该目录，已有会话还必须匹配项目和用户明确指定的 UUID。

```bash
antigravity_bridge="$HOME/.codex/skills/gemini-read-write/scripts/bridge.py"
python3 "$antigravity_bridge" send CONVERSATION_UUID < /absolute/path/to/message.txt
python3 "$antigravity_bridge" new --title '会话标题' --with-message < /absolute/path/to/message.txt
```

1. 续发前用 `status` 核对目标 UUID、项目和标题。上一轮仍在运行时等待空闲。用户明确让 Gemini 处理当前独立任务、又未指定已有会话时，可在与当前工作目录绑定的项目内新建一个会话。省略 `--with-message` 可创建空会话。
2. 通过 stdin 原样提供消息，不把任意文本插入 shell 命令。发送使用 Antigravity 内置 `agentapi send-message`。核对回执中的目标 ID 和消息正文。Antigravity 将 Sidecar 消息写成系统事件并在原会话中处理。如需检查落盘，可只查本次回执对应的 `~/.gemini/antigravity/sidecar_data/codex-conversation-bridge/events/` 事件，或在同一会话确认新回复。结果不明确时先查回执、事件或回复，避免重复发送。
3. 用户只要求发送时，报告已确认的 API 回执或落盘证据。用户要求读取结果时，跟进到本轮有公开回复并结束，或出现需要处理的具体阻塞。

用户已授权设置项目，且实际工作目录尚未注册时，在该目录运行 `python3 "$antigravity_bridge" register --name '项目名'`，核对返回的实际目录和项目 ID 后再执行 `new`。默认复用当前工作目录。续发遇到项目不匹配或环境目录无法核验时停止，保留其他会话。

### 本地接口

`python3 scripts/bridge.py install` 注册并启用本技能的 [Antigravity Sidecar](https://antigravity.google/docs/sidecars/)。Sidecar 由本机桌面应用运行，只接受当前系统用户通过私有 Unix socket 发出的显式请求。凭证由 Antigravity 注入 Sidecar，普通终端无需获取。`register` 使用当前安装版的本地项目 RPC，升级后若接口不可用，报告具体错误。若应用未运行或 Sidecar 无法连通，仍可读本地历史。
