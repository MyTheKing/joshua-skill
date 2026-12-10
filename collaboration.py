"""Per-workspace confirmation for team configuration changes."""

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from uuid import uuid4

from desktop_setup import read_object, write_object


HARNESSES = {
    "codex-desktop": "codex",
    "codex-cli": "codex",
    "antigravity-desktop": "antigravity",
    "agy": "antigravity",
    "claude-cli": "claude",
}
CLI_HARNESSES = {"codex": "codex-cli", "agy": "agy", "claude": "claude-cli"}
HOSTS = ("cmux", "terminal", "orca", "other")


def config_path():
    return Path.home() / ".local/share/codex-gemini-config/collaboration.json"


def current(workspace):
    return read_object(config_path())[1].get(str(workspace))


def choose(args, workspace):
    saved = current(workspace)
    if saved:
        print("已有协作配置：" + json.dumps(saved, ensure_ascii=False), flush=True)
    harnesses = args.harness
    if not harnesses and sys.stdin.isatty():
        print("可选入口：" + ", ".join(HARNESSES))
        harnesses = input("本次实际使用哪些入口？逗号分隔，留空取消：").replace(",", " ").split()
    if not harnesses:
        raise ValueError("本次需确认实际入口。使用 --harness 指定每个已确认的入口。")
    if any(name not in HARNESSES for name in harnesses):
        raise ValueError("未知入口。可选值：" + ", ".join(HARNESSES))
    families = [HARNESSES[name] for name in harnesses]
    if len(set(families)) != len(families):
        raise ValueError("每个产品须选定一个实际接单入口。")

    mode = args.collaboration
    if mode is None and args.command == "init":
        mode = "pending"
    elif mode is None and sys.stdin.isatty():
        answer = input("本次启用跨端协作？输入 yes 或 no，留空取消：").strip().lower()
        mode = {"yes": "enabled", "no": "disabled"}.get(answer)
    if mode is None:
        raise ValueError("本次需确认协作状态。使用 --collaboration enabled 或 disabled。")

    host = args.cli_host
    if mode == "enabled" and len(set(harnesses) & set(CLI_HARNESSES.values())) >= 2 and not host:
        if args.target == "cmux":
            host = "cmux"
        elif sys.stdin.isatty():
            host = input("这些 CLI 实际在哪个宿主协作？cmux、terminal、orca 或 other：").strip()
        if host not in HOSTS:
            raise ValueError("多个 CLI 参与时，使用 --cli-host 指定本轮实际宿主。")

    return {
        "setup_id": str(uuid4()),
        "harnesses": harnesses,
        "collaboration": mode,
        "cli_host": host,
        "confirmed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def save(workspace, selection, state):
    path = config_path()
    original, data = read_object(path)
    data[str(workspace)] = {**selection, "state": state}
    write_object(path, original, data)
    print(f"协作配置 {selection['setup_id']} {state}：{workspace}")
