"""Dispatch and receive coding tasks in the current cmux pane."""

import argparse
import fcntl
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
import unicodedata
from uuid import UUID, uuid4

NAME = "team_cmux"
APP_CLI = Path("Applications/cmux.app/Contents/Resources/bin/cmux")
COORDINATES = ("window_id", "workspace_id", "pane_id", "surface_id")
ENV_COORDINATES = ("CMUX_WORKSPACE_ID", "CMUX_SURFACE_ID", "CMUX_SOCKET_PATH")
DIRECTORY_ENV = "TEAM_CMUX_CWD"
READ_ONLY_ENV = "TEAM_CMUX_READ_ONLY"
CLIENT_PROFILES = {"CODEX_HOME": "codex_home", "CLAUDE_CONFIG_DIR": "claude_config_dir"}
TARGETS = ("codex", "agy", "claude")
VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
MAX_PROMPT = 32 * 1024
# ponytail: bound scrollback reads; use durable receipt files if results outgrow this window.
RECEIPT_SCROLLBACK_LINES = 1000
MAX_SCREEN = 64 * 1024
MAX_FRAME = 512 * 1024


def executable(name):
    command = shutil.which(name)
    if command:
        return command
    if name == "cmux":
        for root in (Path.home(), Path("/")):
            bundled = root / APP_CLI
            if bundled.is_file() and os.access(bundled, os.X_OK):
                return str(bundled)
    raise ValueError(f"The {name} CLI is unavailable on PATH.")


def cmux(*arguments, as_json=True):
    command = [executable("cmux")]
    if as_json:
        command += ["--json", "--id-format", "uuids"]
    result = subprocess.run(
        command + list(arguments), capture_output=True, encoding="utf-8", timeout=8,
    )
    if result.returncode:
        raise ValueError(result.stderr.strip() or result.stdout.strip() or "cmux command failed.")
    if not as_json:
        return result.stdout
    reply = json.loads(result.stdout)
    if not isinstance(reply, dict):
        raise ValueError("cmux did not return a JSON object.")
    return reply


def task_uuid(value):
    if not isinstance(value, str):
        raise ValueError("An ID must be a UUID string.")
    return str(UUID(value))


def caller_context():
    if not all(os.environ.get(key) for key in ENV_COORDINATES[:2]):
        raise ValueError("The process did not inherit a cmux tab. Run the manager from the current cmux terminal or reopen it with the packaged launcher.")
    caller = cmux("identify").get("caller")
    if not isinstance(caller, dict):
        raise ValueError("cmux could not identify the current terminal.")
    coords = {name: task_uuid(caller.get(name)) for name in COORDINATES}
    for env, name in (("CMUX_WORKSPACE_ID", "workspace_id"), ("CMUX_SURFACE_ID", "surface_id")):
        if task_uuid(os.environ[env]) != coords[name]:
            raise ValueError("The cmux caller does not match this terminal's workspace and surface.")
    return coords


def caller_directory():
    return Path(os.environ.get(DIRECTORY_ENV) or Path.cwd()).resolve(strict=True)


def options(coords, *, surface=False):
    args = ["--window", coords["window_id"], "--workspace", coords["workspace_id"]]
    if surface:
        args += ["--surface", coords["surface_id"]]
    return args


def pane_surfaces(coords):
    result = cmux("list-pane-surfaces", *options(coords), "--pane", coords["pane_id"])
    return [task_uuid(row["id"]) for row in result["surfaces"]]


def private_directory(path, *, create=False):
    if create:
        path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
        raise ValueError(f"Unsafe cmux state directory: {path}")
    return path


def jobs(*, create=False):
    return private_directory(Path.home() / ".team-cmux", create=create)


def read_json(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise ValueError(f"Unsafe task file: {path.name}")
        raw = stream.read(MAX_FRAME + 1)
    if len(raw) > MAX_FRAME:
        raise ValueError("Task file exceeds its size limit.")
    document = json.loads(raw)
    if not isinstance(document, dict):
        raise ValueError("Invalid cmux task document.")
    return document


def write_json(folder, name, document):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=folder, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(document, stream, ensure_ascii=False)
        temporary.replace(folder / name)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


def finish_receipt(folder, states, **fields):
    descriptor = os.open(folder / "state.lock", os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    with os.fdopen(descriptor, "rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        receipt = read_json(folder / "state.json")
        if receipt["state"] in states:
            receipt.update(fields)
            write_json(folder, "state.json", receipt)
        return receipt


def caller_is_read_only(caller):
    if os.environ.get(READ_ONLY_ENV) == "1":
        return True
    try:
        entries = list(jobs().iterdir())
    except FileNotFoundError:
        return False
    for folder in entries:
        try:
            task_uuid(folder.name)
            receipt = read_json(private_directory(folder) / "state.json")
        except (FileNotFoundError, ValueError):
            continue
        if (receipt.get("id") == folder.name and receipt.get("active") and receipt.get("read_only") is True
                and all(receipt.get(key) == caller[key] for key in COORDINATES)):
            return True
    return False


def validate_request(target, cwd, title, message, read_only):
    if target not in TARGETS:
        raise ValueError("Choose codex, agy or claude.")
    if not isinstance(cwd, str) or not Path(cwd).is_absolute():
        raise ValueError("The project directory must be absolute.")
    directory = Path(cwd).resolve(strict=True)
    if not directory.is_dir() or directory != caller_directory():
        raise ValueError("Dispatch from the current project directory. Reopen the client there first.")
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 120 or not title.strip().isprintable():
        raise ValueError("The title must be nonempty printable text of at most 120 characters.")
    if not isinstance(message, str) or not message.strip():
        raise ValueError("The task message must be nonempty.")
    message = message.replace("\r\n", "\n")
    if any(c not in "\n\t" and unicodedata.category(c) == "Cc" for c in message):
        raise ValueError("The task message cannot contain control characters.")
    if len(message.encode("utf-8")) > MAX_PROMPT:
        raise ValueError("The task message exceeds its size limit.")
    if not isinstance(read_only, bool):
        raise ValueError("read_only must be a boolean.")
    return {
        "id": str(uuid4()), "target": target, "cwd": str(directory),
        "title": title.strip(), "message": message, "read_only": read_only,
    }


def prompt_for(request):
    tag = request["id"].replace("-", "")[:12]
    return (
        request["message"]
        + "\n\nIn your final terminal reply, put the completion markers on separate lines, plain text. "
        + f"Opening: concatenate TM-REPLY- and {tag}. Then summarize the actual result and verification. "
        + f"Closing: concatenate TM-END- and {tag}. Do not emit these markers until the task is finished."
    )


def screen_reply(screen, task_id):
    tag = task_id.replace("-", "")[:12]
    lines = screen.replace("\0", "").splitlines()
    start = None
    for index, line in enumerate(lines):
        normalized = line.strip(" \t│┃•●◦✦❯›>⏺")
        if normalized == f"TM-REPLY-{tag}":
            start = index
        elif normalized == f"TM-END-{tag}" and start is not None:
            reply = "\n".join(lines[start + 1:index]).strip()
            if reply:
                return reply


def dispatch(target, cwd, title, message, read_only):
    caller = caller_context()
    request = validate_request(target, cwd, title, message, read_only)
    if not read_only and caller_is_read_only(caller):
        raise ValueError("A read-only worker may only dispatch read-only tasks.")
    for name, field in CLIENT_PROFILES.items():
        if os.environ.get(name):
            request[field] = str(Path(os.environ[name]).expanduser().resolve())
    executable(target)
    folder = private_directory(jobs(create=True) / request["id"], create=True)
    receipt = {key: request[key] for key in ("id", "target", "cwd", "title", "read_only")}
    receipt.update(
        backend="cmux", state="starting", placement_verified=False,
        caller_surface_id=caller["surface_id"], **{key: caller[key] for key in COORDINATES[:-1]},
    )
    write_json(folder, "request.json", request)
    write_json(folder, "state.json", receipt)
    launch = shlex.join([sys.executable, str(Path(__file__).resolve()), "worker", receipt["id"]])
    try:
        created = cmux(
            "new-surface", "--type", "terminal", *options(caller), "--pane", caller["pane_id"],
            "--working-directory", receipt["cwd"], "--command", launch, "--focus", "false",
        )
        worker = {key: task_uuid(created.get(key)) for key in COORDINATES}
        if any(worker[key] != caller[key] for key in COORDINATES[:-1]) or worker["surface_id"] == caller["surface_id"]:
            raise ValueError("cmux returned a tab outside the verified calling pane.")
        receipt["surface_id"] = worker["surface_id"]
        for _ in range(5):
            order = pane_surfaces(caller)
            if caller["surface_id"] in order and worker["surface_id"] in order:
                index = order.index(caller["surface_id"])
                if order[index + 1:index + 2] == [worker["surface_id"]]:
                    break
                cmux("reorder-surface", *options(worker, surface=True), "--after", caller["surface_id"], as_json=False)
            time.sleep(0.15)
        else:
            raise ValueError("cmux did not verify placement immediately right of the caller.")
        receipt.update(state="running", active=True, placement_verified=True)
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as error:
        receipt.update(state="failed", error=str(error))
        (folder / "request.json").unlink(missing_ok=True)
    write_json(folder, "state.json", receipt)
    return receipt


def owns_receipt(receipt, caller):
    return (
        receipt.get("caller_surface_id") == caller["surface_id"]
        and all(receipt.get(key) == caller[key] for key in COORDINATES[:-1])
        and receipt.get("cwd") == str(caller_directory())
    )


def read_task(task_id, screen=False):
    if not isinstance(screen, bool):
        raise ValueError("screen must be a boolean.")
    caller = caller_context()
    task_id = task_uuid(task_id)
    folder = private_directory(jobs() / task_id)
    receipt = read_json(folder / "state.json")
    if receipt.get("id") != task_id or not owns_receipt(receipt, caller):
        raise ValueError("Read the task from its original cmux project tab.")
    if not receipt.get("placement_verified"):
        return receipt
    if receipt["state"] not in {"running", "exited"} and not screen:
        return receipt
    try:
        if receipt["surface_id"] not in pane_surfaces(caller):
            raise ValueError("The worker is no longer inside the verified cmux pane.")
        output = cmux("read-screen", *options(receipt, surface=True), "--lines", str(RECEIPT_SCROLLBACK_LINES))
        text = output["text"]
        if not isinstance(text, str):
            raise ValueError("cmux did not return terminal text.")
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as error:
        return receipt | {"receipt_error": str(error)}
    reply = screen_reply(text, task_id)
    if reply and receipt["state"] in {"running", "exited"}:
        receipt = finish_receipt(folder, {"running", "exited"}, state="done", reply=reply)
    elif receipt["state"] == "running" and any(
        phrase in "\n".join(text.splitlines()[-35:])
        for phrase in ("Yes, I trust this folder", "Trust this folder?", "Do you trust the contents of this project?")
    ):
        receipt = receipt | {"state": "awaiting_input", "reason": "The worker is showing its project trust prompt."}
    if screen:
        visible = text.encode("utf-8")
        receipt = receipt | {
            "screen": visible[-MAX_SCREEN:].decode("utf-8", errors="replace"),
            "screen_truncated": len(visible) > MAX_SCREEN,
        }
    return receipt


def list_sessions():
    caller = caller_context()
    surfaces = set(pane_surfaces(caller))
    try:
        entries = list(jobs().iterdir())
    except FileNotFoundError:
        return []
    sessions = []
    for folder in entries:
        try:
            task_uuid(folder.name)
            receipt = read_json(private_directory(folder) / "state.json")
        except FileNotFoundError:
            continue
        except ValueError:
            continue
        if owns_receipt(receipt, caller) and receipt.get("surface_id") in surfaces:
            sessions.append({key: value for key, value in receipt.items() if key != "reply"})
    return sessions


def interactive_command(target, args, context, *, cwd, read_only=False, prompt=None, codex_home=None,
                        claude_config_dir=None):
    environment = dict(os.environ, **{DIRECTORY_ENV: str(cwd)})
    if read_only:
        environment[READ_ONLY_ENV] = "1"
    if codex_home:
        environment["CODEX_HOME"] = codex_home
    if claude_config_dir:
        environment["CLAUDE_CONFIG_DIR"] = claude_config_dir
    exports = ENV_COORDINATES + (DIRECTORY_ENV, READ_ONLY_ENV, *CLIENT_PROFILES)
    if target == "codex":
        command = json.dumps(sys.executable, ensure_ascii=False)
        server_args = json.dumps([str(Path(__file__).resolve()), "mcp"], ensure_ascii=False)
        setting = f"mcp_servers.{NAME}"
        prefix = [
            "--no-daemon", "--no-alt-screen",
            "-c", f"{setting}.command={command}",
            "-c", f"{setting}.args={server_args}",
        ]
        for key in exports:
            if key in environment:
                value = json.dumps(environment[key], ensure_ascii=False)
                prefix += ["-c", f"{setting}.env.{key}={value}"]
        if read_only:
            prefix += ["--sandbox", "read-only", "--ask-for-approval", "never"]
        if prompt is not None:
            args = ["--", prompt]
    elif target == "agy":
        prefix = ["--mode", "plan"] if read_only else []
        if prompt is not None:
            args = [f"--prompt-interactive={prompt}"]
    else:
        entry = {"type": "stdio", "alwaysLoad": True, "command": sys.executable,
                 "args": [str(Path(__file__).resolve()), "mcp"],
                 "env": {key: environment[key] for key in exports if key in environment}}
        configuration = json.dumps({"mcpServers": {NAME: entry}}, ensure_ascii=False)
        settings = {"disableAllHooks": True} if read_only else {}
        # --settings ends the variable-length --mcp-config before any positional prompt.
        prefix = ["--mcp-config", configuration, "--settings", json.dumps(settings)]
        if read_only:
            prefix += ["--permission-mode", "plan", "--tools", "Read,Glob,Grep", "--strict-mcp-config", "--no-chrome"]
        if prompt is not None:
            args = ["--", prompt]
    if not all(os.isatty(fd) for fd in (0, 1, 2)) or not context:
        raise ValueError("An interactive client must run in a visible cmux terminal.")
    return [executable(target), *prefix, *args], environment


def run_worker(task_id):
    task_id = task_uuid(task_id)
    folder = private_directory(jobs() / task_id)
    context = caller_context()
    for _ in range(100):
        receipt = read_json(folder / "state.json")
        if receipt["state"] != "starting":
            break
        time.sleep(0.1)
    else:
        raise ValueError("Timed out waiting for verified cmux placement.")
    if receipt["state"] != "running" or not receipt.get("placement_verified"):
        raise ValueError("The worker did not receive verified cmux placement.")
    if receipt.get("id") != task_id or any(receipt.get(key) != context[key] for key in COORDINATES):
        raise ValueError("This is not the verified cmux worker tab.")
    request_file = folder / "request.json"
    try:
        cwd = Path(receipt["cwd"]).resolve(strict=True)
        if cwd != Path.cwd().resolve(strict=True):
            raise ValueError("The worker is not in the authorized project directory.")
        request = read_json(request_file)
        if any(receipt[key] != request.get(key) for key in ("id", "target", "cwd", "read_only")):
            raise ValueError("Task input differs from its verified receipt.")
        command, env = interactive_command(
            request["target"], [], context, cwd=cwd, read_only=request["read_only"], prompt=prompt_for(request),
            codex_home=request.get("codex_home"), claude_config_dir=request.get("claude_config_dir"),
        )
        request_file.unlink()
        status = subprocess.run(command, cwd=cwd, env=env).returncode
    except (OSError, ValueError) as error:
        request_file.unlink(missing_ok=True)
        finish_receipt(folder, {"running"}, state="failed", active=False, error=str(error))
        raise
    finish_receipt(folder, {"running"}, state="exited", active=False, exit_code=status)
    finish_receipt(folder, {"done"}, active=False)


TOOLS = {
    "dispatch": (dispatch, "Open a verified adjacent tab in the calling cmux pane.", {
        "target": {"type": "string", "enum": list(TARGETS)},
        "cwd": {"type": "string", "description": "The current absolute project directory."},
        "title": {"type": "string", "maxLength": 120},
        "message": {"type": "string"},
        "read_only": {"type": "boolean"},
    }, ["target", "cwd", "title", "message", "read_only"]),
    "read_task": (read_task, "Read a task dispatched from this cmux project tab.", {
        "task_id": {"type": "string", "format": "uuid"},
        "screen": {"type": "boolean", "default": False},
    }, ["task_id"]),
    "list_sessions": (list_sessions, "List workers dispatched from this cmux project tab.", {}, []),
}


def rpc_error(request_id, code, message):
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def handle_message(line):
    try:
        request = json.loads(line)
    except (ValueError, RecursionError):
        return rpc_error(None, -32700, "Invalid JSON.")
    if not isinstance(request, dict) or request.get("jsonrpc") != "2.0" or not isinstance(request.get("method"), str):
        return rpc_error(None, -32600, "Invalid request.")
    if "id" not in request:
        return None
    request_id, method = request["id"], request["method"]
    if type(request_id) not in (int, str, type(None)):
        return rpc_error(None, -32600, "Invalid request ID.")
    params = request.get("params", {})
    if not isinstance(params, dict):
        return rpc_error(request_id, -32602, "params must be an object.")
    if method == "initialize":
        version = params.get("protocolVersion")
        result = {
            "protocolVersion": version if version in VERSIONS else VERSIONS[0],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": NAME, "version": "1.0.0"},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": [
            {"name": name, "description": description, "annotations": {"readOnlyHint": name != "dispatch"},
             "inputSchema": {"type": "object", "properties": fields, "required": required,
                             "additionalProperties": False}}
            for name, (_, description, fields, required) in TOOLS.items()
        ]}
    elif method == "tools/call":
        name = params.get("name")
        tool = TOOLS.get(name) if isinstance(name, str) else None
        if tool is None:
            return rpc_error(request_id, -32602, "Unknown tool.")
        try:
            output = tool[0](**params.get("arguments", {}))
            result = {
                "content": [{"type": "text", "text": json.dumps(output, ensure_ascii=False)}],
                "structuredContent": {"sessions": output} if name == "list_sessions" else output,
            }
        except (OSError, ValueError, TypeError, KeyError, subprocess.TimeoutExpired) as error:
            result = {"isError": True, "content": [{"type": "text", "text": str(error)}]}
    else:
        return rpc_error(request_id, -32601, "Method not found.")
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def serve():
    while line := sys.stdin.buffer.readline(MAX_FRAME + 1):
        if len(line) <= MAX_FRAME:
            response = handle_message(line)
        else:
            while line and not line.endswith(b"\n"):
                line = sys.stdin.buffer.readline(MAX_FRAME + 1)
            response = rpc_error(None, -32700, "MCP frame exceeds its size limit.")
        if response is not None:
            print(json.dumps(response), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    commands.add_parser("mcp", help="Serve MCP over stdio.")
    commands.add_parser("check", help="Verify the calling cmux project tab.")
    commands.add_parser("list", help="List workers in the calling cmux project tab.")
    run = commands.add_parser("run", help="Start an AI client in the current cmux terminal.")
    run.add_argument("target", choices=TARGETS)
    run.add_argument("args", nargs=argparse.REMAINDER)
    worker = commands.add_parser("worker", help=argparse.SUPPRESS)
    worker.add_argument("task_id")
    send = commands.add_parser("dispatch", help="Launch a worker in a verified adjacent tab.")
    send.add_argument("--target", choices=TARGETS, required=True)
    send.add_argument("--cwd", required=True)
    send.add_argument("--title", required=True)
    message = send.add_mutually_exclusive_group(required=True)
    message.add_argument("--message")
    message.add_argument("--prompt-file", type=Path)
    send.add_argument("--read-only", action="store_true")
    read = commands.add_parser("read", help="Read a task's receipt from its originating tab.")
    read.add_argument("task_id")
    read.add_argument("--screen", action="store_true")
    args = parser.parse_args()
    try:
        if args.operation == "mcp":
            serve()
            return
        if args.operation == "worker":
            run_worker(args.task_id)
            return
        if args.operation == "run":
            context = caller_context()
            command, environment = interactive_command(args.target, args.args, context, cwd=Path.cwd().resolve())
            os.execve(command[0], command, environment)
        if args.operation == "dispatch":
            prompt = args.message
            if args.prompt_file:
                with args.prompt_file.open("rb") as stream:
                    prompt = stream.read(MAX_PROMPT + 1).decode("utf-8")
            result = dispatch(args.target, args.cwd, args.title, prompt, args.read_only)
        elif args.operation == "read":
            result = read_task(args.task_id, args.screen)
        elif args.operation == "check":
            context = caller_context()
            if context["surface_id"] not in pane_surfaces(context):
                raise ValueError("The cmux pane no longer contains the caller.")
            result = context | {"cwd": str(caller_directory()), "placement_verified": True}
        else:
            result = list_sessions()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if isinstance(result, dict) and result.get("state") == "failed":
            sys.exit(1)
    except (OSError, ValueError, TypeError, KeyError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
