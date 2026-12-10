"""Run an interactive coding task in a new macOS Terminal window and receive its reply."""

import argparse
import json
import os
from pathlib import Path
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from uuid import UUID, uuid4


HOST_IDS = ("CMUX_WORKSPACE_ID", "CMUX_SURFACE_ID", "ORCA_TERMINAL_HANDLE", "ORCA_AGENT_SESSION_ID")
TARGETS = ("codex", "agy", "claude")
PROJECT_ENV = "TEAM_TERMINAL_PROJECT"
READ_ONLY_ENV = "TEAM_TERMINAL_READ_ONLY"
OPEN = """
on run argv
    tell application "Terminal"
        set originalWindow to missing value
        repeat with win in windows
            repeat with t in tabs of win
                if tty of t is item 2 of argv then set originalWindow to id of win
            end repeat
        end repeat
        if originalWindow is missing value then error "Cannot find the caller's Terminal window."
        set newTab to do script (item 1 of argv)
        set newTTY to tty of newTab
        repeat with win in windows
            repeat with t in tabs of win
                if tty of t is newTTY then
                    if id of win is originalWindow then error "Terminal did not open a separate window."
                    return ((id of win as text) & " " & newTTY)
                end if
            end repeat
        end repeat
        error "Cannot identify the new Terminal window."
    end tell
end run
"""
HISTORY = """
on run argv
    tell application "Terminal"
        if not (exists window id (item 1 of argv as integer)) then return ""
        repeat with t in tabs of window id (item 1 of argv as integer)
            if tty of t is item 2 of argv then
                set tabRef to contents of t
                return "OPEN" & linefeed & (history of tabRef)
            end if
        end repeat
        return ""
    end tell
end run
"""


def terminal(script, *args):
    result = subprocess.run(["/usr/bin/osascript", "-", *args], input=script, text=True,
                            capture_output=True, timeout=30)
    if result.returncode:
        raise ValueError(result.stderr.strip() or "Terminal automation failed.")
    return result.stdout.rstrip("\r\n")


def caller():
    if sys.platform != "darwin" or any(os.environ.get(key) for key in HOST_IDS):
        raise ValueError("Run this command from a local Apple Terminal session.")
    rows = subprocess.check_output(["/bin/ps", "-axo", "pid=,ppid=,tty=,comm="], text=True)
    tree = {}
    for row in rows.splitlines():
        fields = row.split(None, 3)
        if len(fields) == 4:
            tree[int(fields[0])] = (int(fields[1]), fields[2], fields[3])
    pid = os.getpid()
    while pid in tree:
        parent, tty, name = tree[pid]
        if any(marker in name for marker in ("/Orca.app/", "/cmux.app/")):
            break
        if parent == 1 and "/app-server-daemon/releases/" in name and Path(name).name == "codex":
            raise ValueError("Detached Codex daemon: the originating terminal cannot be verified. "
                             "Reopen codex in an Apple Terminal shell with the installed shell integration or codex --no-daemon.")
        owner = tree.get(parent, (None, None, ""))[2]
        if owner in ("/System/Applications/Utilities/Terminal.app/Contents/MacOS/Terminal",
                     "/Applications/Utilities/Terminal.app/Contents/MacOS/Terminal") and tty.startswith("ttys"):
            return f"/dev/{tty}:{pid}"
        pid = parent
    raise ValueError("Cannot verify the calling Terminal window. Use its project shell and CLI.")


def folder(task_id, create=False):
    path = Path.home() / ".team-terminal"
    for item in (path, path / str(UUID(task_id))):
        if create:
            item.mkdir(mode=0o700, exist_ok=(item == path))
        info = item.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError(f"Unsafe task directory: {item}")
    return item


def save(path, data):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     delete=False) as stream:
        json.dump(data, stream, ensure_ascii=False)
    os.replace(stream.name, path)


def load(path):
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def project_directory():
    cwd = Path.cwd().resolve()
    project = os.environ.get(PROJECT_ENV)
    if project and cwd != Path(project):
        raise ValueError("A worker must dispatch from its assigned project directory.")
    return str(cwd)


def dispatch(target, prompt, read_only=False, trust_project=False):
    source = caller()
    project = project_directory()
    if target not in TARGETS or not prompt.strip() or len(prompt.encode()) > 32768 or "\x00" in prompt:
        raise ValueError("Specify codex, agy or claude and a nonempty prompt up to 32 KiB.")
    restricted = os.environ.get("CODEX_PERMISSION_PROFILE", "")
    if (os.environ.get(READ_ONLY_ENV) == "1"
            or restricted and restricted not in ("danger-full-access", ":danger-full-access")
            or os.environ.get("CODEX_SANDBOX_NETWORK_DISABLED") == "1"):
        if not read_only:
            raise ValueError("This session may only dispatch a read-only task.")
    if trust_project and (read_only or target == "claude"):
        raise ValueError("Confirm project trust in the worker window for Claude or a read-only task.")
    binary = shutil.which(target)
    if not binary:
        raise ValueError(f"{target} was not found on PATH.")
    task = str(uuid4())
    job = folder(task, create=True)
    request = {"id": task, "cwd": project, "caller": source, "target": target,
               "read_only": read_only, "trust_project": trust_project, "prompt": prompt, "binary": str(Path(binary).absolute())}
    if target == "codex" and os.environ.get("CODEX_HOME"):
        request["codex_home"] = str(Path(os.environ["CODEX_HOME"]).resolve())
    if target == "claude" and os.environ.get("CLAUDE_CONFIG_DIR"):
        request["claude_config_dir"] = str(Path(os.environ["CLAUDE_CONFIG_DIR"]).expanduser().resolve())
    save(job / "request.json", request)
    command = shlex.join([sys.executable, str(Path(__file__).resolve()), "worker", "--task", task])
    try:
        window, tty = terminal(OPEN, command, source.split(":")[0]).split()
        if not window.isdecimal() or not tty.startswith("/dev/ttys") or tty == source.split(":")[0]:
            raise ValueError("Terminal did not return a separate worker window.")
        save(job / "window.json", {"window": window, "tty": tty})
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        save(job / "exit.json", {"state": "failed", "error": str(error)})
        return {"id": task, **load(job / "exit.json")}
    return {"id": task, "state": "started", "cwd": request["cwd"], "window": window, "tty": tty}


def result_text(screen, task):
    tag = task.replace("-", "")
    start = None
    lines = screen.splitlines()
    for index, line in enumerate(lines):
        token = line.strip(" \t│┃•●◦✦❯›>")
        if token == "REPLY-" + tag:
            start = index + 1
        elif token == "END-" + tag and start is not None:
            reply = "\n".join(lines[start:index]).strip()
            if reply:
                return reply
    return None


def read_task(task_id):
    job = folder(task_id)
    req = load(job / "request.json")
    if req["caller"] != caller() or req["cwd"] != project_directory():
        raise ValueError("Read the task from the same project and original Terminal session.")
    status = {"id": req["id"], "target": req["target"], "cwd": req["cwd"]}
    if (job / "reply.json").exists():
        return {**status, "state": "done", "reply": load(job / "reply.json")}
    if (job / "window.json").exists():
        window = load(job / "window.json")
        status.update(window)
        screen = terminal(HISTORY, window["window"], window["tty"])
        reply = result_text(screen, req["id"])
        if reply:
            save(job / "reply.json", reply)
            return {**status, "state": "done", "reply": reply}
        if not (job / "exit.json").exists():
            if not screen:
                return {**status, "state": "closed", "error": "Worker window closed before a reply was collected."}
            visible = screen.rstrip().splitlines()[-25:]
            if any(hint in line for line in visible for hint in
                   ("Do you trust the contents of this project?", "Yes, I trust this folder")):
                return {**status, "state": "awaiting_input", "reason": "Confirm project trust in the worker window."}
    if (job / "exit.json").exists():
        return {**status, **load(job / "exit.json")}
    return {**status, "state": "running"}


def worker(task_id):
    job = folder(task_id)
    req = load(job / "request.json")
    for _ in range(100):
        if (job / "window.json").exists():
            break
        time.sleep(.1)
    if caller().split(":")[0] != load(job / "window.json")["tty"]:
        raise ValueError("Worker is not inside its assigned terminal.")
    task = req["id"]
    tag = task.replace("-", "")
    prompt = (req["prompt"] + "\n\n在最终可见答复中把开始标记、交付内容和结束标记分行输出，"
              f"开始标记拼接 REPLY- 和 {tag}，结束标记拼接 END- 和 {tag}。"
              "向直接上游报告实际成果、验证及阻塞；只在任务完成时输出这对标记。")
    env = os.environ.copy()
    env[PROJECT_ENV] = req["cwd"]
    args = [req["binary"]]
    if req["read_only"]:
        env[READ_ONLY_ENV] = "1"
    if req["target"] == "codex":
        if "codex_home" in req:
            env["CODEX_HOME"] = req["codex_home"]
        args += ["--no-daemon", "--no-alt-screen"]
        if req.get("trust_project"):
            project = json.dumps(req["cwd"], ensure_ascii=False)
            args += ["-c", f'projects.{project}.trust_level="trusted"']
        if req["read_only"]:
            args += ["--sandbox", "read-only"]
        args += ["--", prompt]
    elif req["target"] == "agy":
        if req.get("trust_project"):
            args += ["--settings", json.dumps({"trustedWorkspaces": [req["cwd"]]}, ensure_ascii=False)]
        if req["read_only"]:
            args += ["--sandbox", "--mode", "plan"]
        args += ["--prompt-interactive=" + prompt]
    elif req["target"] == "claude":
        if "claude_config_dir" in req:
            env["CLAUDE_CONFIG_DIR"] = req["claude_config_dir"]
        if req["read_only"]:
            args += ["--permission-mode", "plan", "--tools", "Read,Glob,Grep",
                     "--disallowedTools", "mcp__*", "--strict-mcp-config",
                     "--mcp-config", '{"mcpServers":{}}', "--settings", '{"disableAllHooks":true}']
        args += ["--", prompt]
    else:
        raise ValueError("Unknown worker target.")
    try:
        exit_code = subprocess.run(args, cwd=req["cwd"], env=env).returncode
        save(job / "exit.json", {"state": "exited" if not exit_code else "failed", "exit_code": exit_code})
    except OSError as error:
        save(job / "exit.json", {"state": "failed", "error": str(error)})
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    commands.add_parser("check", help="Verify this project shell belongs to Apple Terminal.")
    send = commands.add_parser("dispatch")
    send.add_argument("--target", required=True, choices=TARGETS)
    send.add_argument("--prompt", required=True)
    send.add_argument("--read-only", action="store_true")
    send.add_argument("--trust-project", action="store_true", help="Trust the already-authorized current project for this worker session.")
    for name in ("read", "worker"):
        commands.add_parser(name).add_argument("--task", required=True)
    args = parser.parse_args()
    if args.operation == "check":
        print(json.dumps({"host": "Apple_Terminal", "caller": caller(), "cwd": str(Path.cwd())}, ensure_ascii=False))
        return 0
    if args.operation == "worker":
        worker(args.task)
        return 0
    receipt = dispatch(args.target, args.prompt, args.read_only, args.trust_project) if args.operation == "dispatch" else read_task(args.task)
    print(json.dumps(receipt, ensure_ascii=False))
    return int(receipt["state"] in {"failed", "closed", "exited"})


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
