# Codex → Antigravity / Gemini 联调技能包

本套件让 Codex 读写 Antigravity 桌面会话，并通过用户可见的终端操作 Antigravity CLI（`agy`）。[Gemini 分发包](../../gemini/) 包含反向协作规则与 Skills。双端安装请在仓库根目录运行 `python3 sync.py sync --target auto`。

## 文件

- `gemini-read-write/SKILL.md` 包含选路、项目核对、发送和读取规范。
- `gemini-read-write/scripts/` 包含 Sidecar 桥接器、记录读取器、macOS 终端启动脚本和两份离线测试。
- `sidecar.template.json` 是 Sidecar 定义模板。安装器用它核对注册冲突，`bridge.py install` 用目的机的 Python 和安装路径生成实际定义。
- `install.py` 将技能安装到目标家目录的 `.codex/skills/gemini-read-write`，并在 `.gemini/config` 下注册并启用 `codex-conversation-bridge`。

## 安装

需要 Python 3.10+ 和 Codex。桌面功能需要支持 Sidecar 的 Antigravity 桌面应用、本地项目和 Unix 域套接字。可见 CLI 需要已登录的 `agy`。随包的自动打开脚本适用于 macOS Terminal.app，其他系统可手动在前台终端运行 `agy`。本次在 macOS 离线验证了安装和卸载。

> **安装提醒**：本目录的 `install.py` 仅安装 `gemini-read-write` 传输 Skill 与 Sidecar，**不会安装**共享技能（`team-workflow`、`implementation-verification-loop`）或工作流规则。安装共享技能与完整协作配置，请回到顶层仓库根目录运行 `python3 sync.py sync --target auto`（或 `--target codex`）。仅需单独维护这套传输工具时，可执行以下命令：

```bash
python3 install.py --dry-run
python3 install.py
```

安装后重启 Antigravity 桌面应用来加载 Sidecar。Codex 当前会话未识别新技能时，打开一个新会话。

- `--home /absolute/path` 指定安装家目录，可与其他参数组合做隔离验证。日常使用请安装到实际家目录，或确保相关客户端也使用同一目标家目录。
- `--skip-sidecar` 仅管理 Codex 技能，适用于只使用 CLI 或本地记录读取的安装。
- `--uninstall` 移除本包的技能文件、Sidecar 定义和启用条目。预览卸载可加 `--dry-run`。对仅安装技能的目录，可用 `--uninstall --skip-sidecar`。
- 安装器允许重复安装相同文件。遇到已修改的技能文件或冲突的 Sidecar 定义时会退出。已有定义使用不同 Python 路径时，可用定义的 `command` 字段对应的解释器重试。

## 在可见终端操作 CLI

Orca 和 cmux 中的协作用各自的原生终端；在 macOS 苹果自带「终端」里，使用已安装的共享 `team-workflow` 即可在新的终端窗口拉起对端工作并回传结果。仅当需要手工打开或恢复前台 `Terminal.app` 标签时，可从目标项目的实际工作目录运行本包以下命令（指定 `--conversation CONVERSATION_UUID` 可恢复已有会话）。

```bash
scripts="$HOME/.codex/skills/gemini-read-write/scripts"
osascript "$scripts/open_cli.applescript" "$PWD" "$(command -v agy)"
python3 "$scripts/read_transcript.py" --cli CONVERSATION_UUID --limit 6
```

在前台终端输入消息并核对回复。若需传入首条消息，使用 `--prompt-interactive`，把正文作为独立参数。遇到登录或授权提示时在终端完成。

## 读写桌面会话

```bash
scripts="$HOME/.codex/skills/gemini-read-write/scripts"
python3 "$scripts/bridge.py" list --project-id PROJECT_UUID
python3 "$scripts/bridge.py" status CONVERSATION_UUID
python3 "$scripts/read_transcript.py" CONVERSATION_UUID --limit 20
python3 "$scripts/bridge.py" send CONVERSATION_UUID < /absolute/path/to/message.txt
```

发送时从目标项目的实际工作目录运行，先核对会话 UUID、项目与空闲状态。已授权新建会话时，可运行 `python3 "$scripts/bridge.py" new --title '会话标题' --with-message < /absolute/path/to/message.txt`。应用离线时仍可读取已落盘的记录。

## 配对反向套件

1. 在仓库根目录运行 `python3 sync.py sync --target auto`，安装此电脑上可用的双向协作组件。
2. 需要 Codex 桌面接单时，按[仓库安装说明](../../../README.md)检查本机桌面桥是否就绪。
3. 两边选择对应的实际项目目录。Codex 侧以 Antigravity 项目和会话 UUID 核对目标，Antigravity 侧按反向套件规则核对 Codex 项目和会话。两边的会话 ID 各自独立。

## 离线自检

在套件目录运行下列命令。临时家目录用于隔离安装与卸载。

```bash
python3 -B gemini-read-write/scripts/test_bridge.py
python3 -B gemini-read-write/scripts/test_read_transcript.py
(
  set -e
  test_home="$(mktemp -d /tmp/codex-gemini-kit.XXXXXX)"
  trap 'rm -rf -- "$test_home"' EXIT
  python3 install.py --home "$test_home" --dry-run
  test -z "$(ls -A "$test_home")"
  python3 install.py --home "$test_home"
  test -f "$test_home/.gemini/config/sidecars/codex-conversation-bridge/sidecar.json"
  python3 install.py --home "$test_home" --uninstall
  test ! -e "$test_home/.codex/skills/gemini-read-write/SKILL.md"
)
```
