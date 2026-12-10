#!/usr/bin/env python3
"""Cross-platform (macOS / Linux / Windows) Codex bridge over local stdio MCP or JSON CLI.

Provides:
- codex_resolve_project: map a working directory to its exact Codex Desktop App project name
- codex_read_session: read-only lookup of local Codex CLI & Desktop App sessions
- codex_new / codex_send / codex_threads / codex_result / codex_stop: headless Codex CLI workers
"""
from __future__ import annotations

from collections import deque
from contextlib import closing
import json
import math
import os
from pathlib import Path
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid

IS_WINDOWS = os.name == "nt"

if IS_WINDOWS:
    import ctypes
    import msvcrt
else:
    import fcntl


def default_codex_executable() -> str:
    if IS_WINDOWS:
        local_app = Path(os.environ.get("LOCALAPPDATA", ""))
        roaming_app = Path(os.environ.get("APPDATA", ""))
        candidates = [
            local_app / "Programs" / "Codex" / "resources" / "codex-cli" / "bin" / "codex.exe",
            local_app / "Programs" / "ChatGPT" / "resources" / "codex-cli" / "bin" / "codex.exe",
            roaming_app / "npm" / "codex.cmd",
        ]
        for candidate in candidates:
            if candidate.is_file():
                return str(candidate)
        for name in ("codex.exe", "codex.cmd", "codex"):
            found = shutil.which(name)
            if found:
                return found
        return "codex"

    for candidate in (
        Path("/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex"),
        Path("/Applications/Codex.app/Contents/Resources/codex-cli/bin/codex"),
        Path.home() / "Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex",
        Path.home() / "Applications/Codex.app/Contents/Resources/codex-cli/bin/codex",
    ):
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return shutil.which("codex") or str(Path.home() / ".local/bin/codex")


ROOT = Path(os.environ.get("CODEX_BRIDGE_STATE", Path.home() / ".codex-bridge-state"))
CODEX = os.environ.get("CODEX_BRIDGE_EXECUTABLE") or default_codex_executable()
CODEX_HOME = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
DEPTH = "CODEX_BRIDGE_DELEGATION_DEPTH"
ACTIVE = {"starting", "running"}

GUARD_BASE = (
    "Complete this bounded delegated task in the supplied working directory. "
    "Do not invoke Antigravity, Codex, Claude Code, another agent runner, or delegate this task. "
    "Never read or reveal credentials, tokens, or unrelated private data. "
    "Preserve existing unrelated changes. Do not commit, push, create a PR, or change "
    "branches unless this task explicitly requests it. Report changed paths, actual "
    "working directory, checks and results, and unresolved issues. If a required action "
    "is blocked by sandbox permissions, report the blocker; do not bypass permissions."
)

MODE_INSTRUCTIONS = {
    "review": "Mode is REVIEW (read-only). Inspect files and report findings without modifying any files.",
    "plan": "Mode is PLAN (read-only). Analyze the codebase and return an actionable plan without modifying any files.",
    "edit": "Mode is EDIT (workspace-write). Modify only the files authorized in the task scope and report all changes.",
}

MODE_SANDBOX = {
    "review": "read-only",
    "plan": "read-only",
    "edit": "workspace-write",
}


def safe_chmod(path: Path, mode: int) -> None:
    if not IS_WINDOWS:
        try:
            os.chmod(path, mode)
        except OSError:
            pass


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False, encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False)
        handle.write("\n")
        temp = handle.name
    safe_chmod(Path(temp), 0o600)
    os.replace(temp, path)


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def valid_id(value: str) -> str:
    if not isinstance(value, str) or str(uuid.UUID(value)) != value:
        raise ValueError("threadId must be a full lowercase UUID returned by codex_new")
    return value


def text_arg(value: str, name: str, limit: int = 100000) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit or "\x00" in value:
        raise ValueError(f"{name} must be nonempty text, at most {limit} characters, with no NUL")
    return value


def number(value: float | int, name: str, low: float, high: float) -> float | int:
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not low <= value <= high or not math.isfinite(value):
        raise ValueError(f"{name} must be a number from {low} to {high}")
    return value


def thread_dir(thread_id: str) -> Path:
    directory = ROOT / valid_id(thread_id)
    if not (directory / "thread.json").is_file():
        raise ValueError("Unknown bridge thread; use codex_read_session for existing non-bridge Codex sessions")
    return directory


def lock_thread(directory: Path):
    lock_path = directory / "lock"
    if IS_WINDOWS:
        handle = lock_path.open("a+b")
        try:
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            handle.close()
            raise ValueError("TURN_RUNNING: wait for codex_result or cancel with codex_stop") from None
        return handle

    handle = lock_path.open("a+")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        raise ValueError("TURN_RUNNING: wait for codex_result or cancel with codex_stop") from None
    return handle


def release_lock(handle) -> None:
    if handle is None:
        return
    if IS_WINDOWS:
        try:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
    handle.close()


def process_start(pid: int | None) -> str:
    if not isinstance(pid, int) or pid <= 0:
        return ""
    if IS_WINDOWS:
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return ""
        try:
            exit_code = ctypes.c_ulong()
            if ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)) and exit_code.value == STILL_ACTIVE:
                return f"win-pid:{pid}"
            return ""
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)

    result = subprocess.run(["/bin/ps", "-p", str(pid), "-o", "lstart="], capture_output=True, text=True, timeout=3)
    return result.stdout.strip() if result.returncode == 0 else ""


def orphaned(state: dict) -> bool:
    return bool(state.get("workerStart")) and process_start(state.get("workerPid")) != state["workerStart"]


def events(path: Path):
    if path.exists():
        with path.open(encoding="utf-8", errors="replace") as handle:
            for line in handle:
                try:
                    item = json.loads(line)
                    if isinstance(item, dict):
                        yield item
                except json.JSONDecodeError:
                    continue


def output_details(turn_dir: Path) -> dict:
    codex_thread_id = None
    completed = False
    failed = False
    usage = None
    texts: list[str] = []
    tools: list[str] = []
    errors: list[str] = []
    warnings: list[str] = []

    for event in events(turn_dir / "events.jsonl"):
        etype = event.get("type")
        if etype == "thread.started" and isinstance(event.get("thread_id"), str):
            codex_thread_id = event["thread_id"]
        elif etype == "item.completed":
            item = event.get("item")
            if not isinstance(item, dict):
                continue
            itype = item.get("type")
            if itype == "agent_message":
                text = item.get("text")
                if isinstance(text, str) and text:
                    texts.append(text)
            elif itype == "command_execution":
                tools.append("command_execution")
            elif itype == "file_change":
                tools.append("file_change")
            elif itype == "mcp_tool_call":
                tools.append(f"mcp:{item.get('tool', 'unknown')}")
            elif itype == "web_search":
                tools.append("web_search")
            elif itype == "error":
                msg = item.get("message")
                if isinstance(msg, str) and msg:
                    warnings.append(msg)
        elif etype == "turn.completed":
            completed = True
            if isinstance(event.get("usage"), dict):
                usage = event["usage"]
        elif etype == "turn.failed":
            failed = True
            err = event.get("error")
            msg = err.get("message") if isinstance(err, dict) else str(err)
            if msg:
                errors.append(msg)
        elif etype == "error":
            msg = event.get("message")
            if isinstance(msg, str) and msg:
                errors.append(msg)

    last_msg_path = turn_dir / "last_message.txt"
    final_text = ""
    if last_msg_path.is_file():
        final_text = last_msg_path.read_text(encoding="utf-8", errors="replace").strip()
    if not final_text and texts:
        final_text = "\n\n".join(texts)
    final_text = final_text[-24000:]

    return {
        "codexThreadId": codex_thread_id,
        "completed": completed,
        "failed": failed,
        "usage": usage,
        "result": final_text,
        "recentTools": tools[-20:],
        "errors": errors[-10:],
        "warnings": warnings[-10:],
    }


def snapshot(thread_id: str) -> dict:
    directory = thread_dir(thread_id)
    thread = read_json(directory / "thread.json")
    turn_dir = directory / thread["turnId"]
    state = read_json(turn_dir / "state.json")
    if state["status"] in ACTIVE:
        if IS_WINDOWS:
            if state.get("workerPid") and orphaned(state):
                state.update(
                    status="cancelled" if (turn_dir / "cancel").exists() else "interrupted",
                    endedAt=time.time(),
                    error="Worker exited before recording a final result",
                )
                write_json(turn_dir / "state.json", state)
        else:
            try:
                handle = lock_thread(directory)
            except ValueError:
                pass
            else:
                try:
                    state = read_json(turn_dir / "state.json")
                    if state["status"] in ACTIVE:
                        state.update(
                            status="cancelled" if (turn_dir / "cancel").exists() else "interrupted",
                            endedAt=time.time(),
                            error="Worker exited before recording a final result",
                        )
                        write_json(turn_dir / "state.json", state)
                finally:
                    handle.close()

    details = output_details(turn_dir)
    codex_thread_id = details["codexThreadId"] or thread.get("codexThreadId") or state.get("codexThreadId")

    answer = {
        **thread,
        **state,
        "codexThreadId": codex_thread_id,
        "running": state["status"] in ACTIVE,
        "actualProject": thread["project"],
        "elapsedSeconds": round((state.get("endedAt") or time.time()) - state["startedAt"], 1),
        "result": details["result"],
        "recentTools": details["recentTools"],
        "errors": details["errors"],
        "warnings": details["warnings"],
        "eventsPath": str(turn_dir / "events.jsonl"),
        "stderrPath": str(turn_dir / "stderr.log"),
        "resumeCommand": f"codex resume {codex_thread_id}" if codex_thread_id else None,
    }
    if answer["running"] and orphaned(state):
        answer.update(
            orphaned=True,
            error="Worker exited but Codex still holds the session lock; cancel or wait before resuming",
        )
    if details["usage"] is not None:
        answer["usage"] = details["usage"]
    return answer


def build_prompt(thread: dict, message: str, first: bool) -> str:
    if not first:
        return (
            f"[Delegation Guard: {MODE_INSTRUCTIONS[thread['mode']]} "
            "Do not invoke Antigravity, Codex, Claude Code, or another agent runner.]\n\n"
            f"{message}"
        )
    return (
        f"[Delegation Guard]\n{GUARD_BASE}\n{MODE_INSTRUCTIONS[thread['mode']]}\n\n"
        f"[Task]\n{message}"
    )


def launch(thread: dict, message: str, first: bool) -> dict:
    if os.environ.get(DEPTH, "0") != "0":
        raise ValueError("RECURSION_BLOCKED: delegated Codex tasks cannot delegate again")
    message = text_arg(message, "message")

    directory = ROOT / thread["threadId"]
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    handle = lock_thread(directory)
    try:
        if not first:
            thread = read_json(directory / "thread.json")
            if not thread.get("codexThreadId"):
                raise ValueError("SESSION_NOT_READY: initial turn did not record a Codex thread ID; cannot resume")
        thread = {**thread, "turnId": str(uuid.uuid4())}
        turn_dir = directory / thread["turnId"]
        turn_dir.mkdir(mode=0o700)
        prompt_text = build_prompt(thread, message, first)
        prompt_path = turn_dir / "prompt.txt"
        prompt_path.write_text(prompt_text, encoding="utf-8")
        safe_chmod(prompt_path, 0o600)
        state = {"status": "starting", "startedAt": time.time(), "first": first}
        write_json(turn_dir / "state.json", state)
        write_json(directory / "thread.json", thread)

        if IS_WINDOWS:
            # Release parent lock so detached Windows worker can acquire it immediately.
            release_lock(handle)
            handle = None
            flags = (
                getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                | getattr(subprocess, "DETACHED_PROCESS", 0)
                | getattr(subprocess, "CREATE_NO_WINDOW", 0)
            )
            with (turn_dir / "worker.log").open("w", encoding="utf-8") as log:
                try:
                    subprocess.Popen(
                        [sys.executable, str(Path(__file__).resolve()), "_worker", thread["threadId"], thread["turnId"], "-1"],
                        stdin=subprocess.DEVNULL,
                        stdout=log,
                        stderr=log,
                        creationflags=flags,
                    )
                except OSError as error:
                    state.update(status="failed", endedAt=time.time(), error=str(error))
                    write_json(turn_dir / "state.json", state)
                    raise
        else:
            with (turn_dir / "worker.log").open("w", encoding="utf-8") as log:
                try:
                    subprocess.Popen(
                        [sys.executable, str(Path(__file__).resolve()), "_worker", thread["threadId"], thread["turnId"], str(handle.fileno())],
                        stdin=subprocess.DEVNULL,
                        stdout=log,
                        stderr=log,
                        start_new_session=True,
                        pass_fds=(handle.fileno(),),
                    )
                except OSError as error:
                    state.update(status="failed", endedAt=time.time(), error=str(error))
                    write_json(turn_dir / "state.json", state)
                    raise
    finally:
        if handle is not None:
            handle.close()
    return snapshot(thread["threadId"])


def command(thread: dict, turn_dir: Path, first: bool) -> list[str]:
    sandbox = MODE_SANDBOX[thread["mode"]]
    last_msg = str(turn_dir / "last_message.txt")

    if first:
        args = [CODEX, "exec", "--json", "-s", sandbox, "-C", thread["project"], "-o", last_msg]
    else:
        args = [CODEX, "exec", "resume", "--json", "-c", f'sandbox_mode="{sandbox}"', "-o", last_msg]

    if thread.get("skipGitRepoCheck", True):
        args.append("--skip-git-repo-check")
    if thread.get("model"):
        args += ["-m", thread["model"]]
    if thread.get("reasoningEffort"):
        args += ["-c", f'model_reasoning_effort="{thread["reasoningEffort"]}"']

    if first:
        args.append("-")
    else:
        args += [thread["codexThreadId"], "-"]
    return args


def terminate(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    if IS_WINDOWS:
        try:
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, timeout=5)
        except Exception:
            try:
                process.terminate()
            except OSError:
                pass
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        return

    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()


def worker(thread_id: str, turn_id: str, lock_fd: int) -> None:
    directory = thread_dir(thread_id)
    win_lock = None
    if IS_WINDOWS:
        for _ in range(20):
            try:
                win_lock = lock_thread(directory)
                break
            except ValueError:
                time.sleep(0.1)

    thread = read_json(directory / "thread.json")
    turn_dir = directory / valid_id(turn_id)
    state = read_json(turn_dir / "state.json")
    process = None

    def interrupted(_signum, _frame):
        raise InterruptedError("Worker interrupted")

    if not IS_WINDOWS:
        signal.signal(signal.SIGTERM, interrupted)

    try:
        if thread["turnId"] != turn_id:
            raise ValueError("Worker turn does not match current thread")
        state.update(workerPid=os.getpid(), workerStart=process_start(os.getpid()))
        write_json(turn_dir / "state.json", state)
        environment = {**os.environ, DEPTH: "1"}
        with (
            (turn_dir / "prompt.txt").open(encoding="utf-8") as prompt,
            (turn_dir / "events.jsonl").open("w", encoding="utf-8") as output,
            (turn_dir / "stderr.log").open("w", encoding="utf-8") as error,
        ):
            popen_kwargs: dict = {
                "cwd": thread["project"],
                "env": environment,
                "stdin": prompt,
                "stdout": output,
                "stderr": error,
            }
            if IS_WINDOWS:
                popen_kwargs["creationflags"] = (
                    getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                    | getattr(subprocess, "CREATE_NO_WINDOW", 0)
                )
            else:
                popen_kwargs["start_new_session"] = True
                if lock_fd >= 0:
                    popen_kwargs["pass_fds"] = (lock_fd,)

            process = subprocess.Popen(command(thread, turn_dir, state["first"]), **popen_kwargs)
            state.update(status="running", pid=process.pid, pidStart=process_start(process.pid))
            write_json(turn_dir / "state.json", state)
            deadline = time.monotonic() + thread["timeoutSeconds"]
            while process.poll() is None:
                if (turn_dir / "cancel").exists() or time.monotonic() >= deadline:
                    state["status"] = "cancelled" if (turn_dir / "cancel").exists() else "timed_out"
                    terminate(process)
                    break
                time.sleep(0.2)
            state["exitCode"] = process.returncode

        details = output_details(turn_dir)
        if details["codexThreadId"] and not thread.get("codexThreadId"):
            thread["codexThreadId"] = details["codexThreadId"]
            write_json(directory / "thread.json", thread)
        if details["codexThreadId"]:
            state["codexThreadId"] = details["codexThreadId"]

        if state["status"] == "running":
            if details["failed"] or process.returncode != 0 or not details["completed"]:
                first_err = details["errors"][0] if details["errors"] else None
                state.update(
                    status="failed",
                    error=first_err or "Codex exited without completing the turn; inspect errors and stderrPath",
                )
            else:
                state["status"] = "completed"
    except BaseException as error:
        state.update(status="failed", error=f"{type(error).__name__}: {error}")
    finally:
        if process is not None:
            terminate(process)
        state["endedAt"] = time.time()
        write_json(turn_dir / "state.json", state)
        if IS_WINDOWS:
            release_lock(win_lock)
        elif lock_fd >= 0:
            os.close(lock_fd)


def extract_rollout_text(content) -> str:
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, list):
        return ""
    parts = []
    for block in content:
        if not isinstance(block, dict):
            continue
        if block.get("type") in {"input_text", "output_text", "text"}:
            text = block.get("text")
            if isinstance(text, str) and text.strip():
                parts.append(text.strip())
    return "\n\n".join(parts)


def read_rollout_messages(rollout_path: Path, limit: int) -> tuple[list[dict], bool]:
    messages: deque[dict] = deque(maxlen=limit)
    partial_record = False
    if not rollout_path.is_file():
        raise ValueError(f"Rollout file not found: {rollout_path}")
    with rollout_path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                if not line.endswith("\n"):
                    partial_record = True
                    break
                continue
            if not isinstance(record, dict) or record.get("type") != "response_item":
                continue
            payload = record.get("payload")
            if not isinstance(payload, dict) or payload.get("type") != "message":
                continue
            role = payload.get("role")
            if role not in {"user", "assistant"}:
                continue
            text = extract_rollout_text(payload.get("content"))
            if not text:
                continue
            entry = {"role": role, "text": text[-8000:]}
            if payload.get("phase"):
                entry["phase"] = payload["phase"]
            if record.get("timestamp"):
                entry["timestamp"] = record["timestamp"]
            messages.append(entry)
    return list(messages), partial_record


def read_codex_session(args: dict) -> dict:
    db_path = CODEX_HOME / "state_5.sqlite"
    if not db_path.is_file():
        raise ValueError(f"Codex local index not found at {db_path}")

    session_id = text_arg(args["sessionId"], "sessionId", 200) if "sessionId" in args else None
    title = text_arg(args["title"], "title", 500) if "title" in args else None
    project = text_arg(args["project"], "project", 4096) if "project" in args else None
    limit = int(number(args.get("limit", 20), "limit", 1, 100))
    list_only = bool(args.get("listOnly", False))

    clauses = ["archived = 0"]
    params: list = []
    if session_id:
        clauses.append("id = ?")
        params.append(session_id)
    if title:
        clauses.append("(title LIKE ? OR name LIKE ?)")
        params.extend([f"%{title}%", f"%{title}%"])
    if project:
        clauses.append("cwd LIKE ?")
        params.append(f"%{project}%")

    where_sql = " AND ".join(clauses)
    query = (
        "SELECT id, title, name, cwd, rollout_path, source, model, updated_at, created_at "
        f"FROM threads WHERE {where_sql} ORDER BY updated_at DESC LIMIT ?"
    )
    params.append(limit if (list_only or (not session_id and not title)) else 10)

    with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        rows = [dict(row) for row in conn.execute(query, params).fetchall()]

    if list_only or (not session_id and not title):
        return {
            "sessions": [
                {
                    "sessionId": r["id"],
                    "title": r["name"] or r["title"],
                    "cwd": r["cwd"],
                    "source": r["source"],
                    "model": r["model"],
                    "updatedAt": r["updated_at"],
                }
                for r in rows
            ]
        }

    if not rows:
        raise ValueError("No matching Codex session found in local index")
    if len(rows) > 1 and not session_id:
        exact = [r for r in rows if title in (r.get("title"), r.get("name"))]
        if len(exact) == 1:
            rows = exact
        else:
            matches = [
                {"sessionId": r["id"], "title": r["name"] or r["title"], "cwd": r["cwd"], "updatedAt": r["updated_at"]}
                for r in rows[:10]
            ]
            return {"ambiguous": True, "message": "Multiple matching sessions; specify sessionId or narrow project/title", "matches": matches}

    row = rows[0]
    rollout = Path(row["rollout_path"]) if row.get("rollout_path") else None
    if not rollout:
        raise ValueError("Matched Codex session has no rollout_path recorded")
    messages, partial = read_rollout_messages(rollout, limit)
    return {
        "sessionId": row["id"],
        "title": row["name"] or row["title"],
        "cwd": row["cwd"],
        "source": row["source"],
        "model": row["model"],
        "updatedAt": row["updated_at"],
        "partialRecord": partial,
        "messageCount": len(messages),
        "messages": messages,
    }


def norm_path_key(path: Path) -> str:
    text = str(path.resolve())
    return text.lower() if IS_WINDOWS else text


def resolve_codex_project(args: dict) -> dict:
    directory = Path(text_arg(args["directory"], "directory", 4096)).expanduser()
    if not directory.is_absolute() or not directory.is_dir():
        raise ValueError("directory must be an existing absolute directory")
    resolved_key = norm_path_key(directory)
    resolved_str = str(directory.resolve())

    db_path = CODEX_HOME / "state_5.sqlite"
    if not db_path.is_file():
        raise ValueError(f"Codex local index not found at {db_path}")

    with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT p.id, p.name, r.path, r.position "
            "FROM projects p JOIN project_roots r ON p.id = r.project_id "
            "ORDER BY r.position ASC, p.position ASC"
        ).fetchall()

    primary_matches = []
    secondary_matches = []
    for row in rows:
        raw_path = row["path"]
        if not raw_path:
            continue
        try:
            cand = Path(raw_path).expanduser()
            cand_key = norm_path_key(cand)
            cand_str = str(cand.resolve())
        except OSError:
            continue
        if cand_key == resolved_key:
            entry = {
                "projectId": row["id"],
                "projectName": row["name"],
                "rootPath": raw_path,
                "resolvedPath": cand_str,
                "position": row["position"],
            }
            if row["position"] == 0:
                primary_matches.append(entry)
            else:
                secondary_matches.append(entry)

    if len(primary_matches) == 1:
        return {"matched": True, "directory": resolved_str, **primary_matches[0]}
    if len(primary_matches) > 1:
        return {
            "matched": False,
            "ambiguous": True,
            "directory": resolved_str,
            "message": "Multiple Codex projects share this primary directory; ask user before sending",
            "candidates": primary_matches,
        }
    if len(secondary_matches) == 1:
        return {
            "matched": False,
            "ambiguous": True,
            "directory": resolved_str,
            "message": "Directory only appears as a secondary root in a multi-folder Codex project; confirm with user before sending",
            "candidates": secondary_matches,
        }
    return {
        "matched": False,
        "ambiguous": False,
        "directory": resolved_str,
        "message": "No Codex Desktop project matches this exact directory; open this directory in Codex first or confirm target project with user",
        "candidates": secondary_matches,
    }


def call_tool(name: str, args: dict) -> dict:
    if not isinstance(args, dict):
        raise ValueError("arguments must be a JSON object")
    schema = next((t["inputSchema"] for t in TOOLS if t["name"] == name), None)
    if not schema:
        raise ValueError(f"Unknown tool: {name}")
    if set(args) - set(schema["properties"]) or set(schema.get("required", [])) - set(args):
        raise ValueError("Unknown or missing arguments; consult tools/list")

    if name == "codex_new":
        project = Path(text_arg(args["project"], "project", 4096)).expanduser()
        if not project.is_absolute() or not project.is_dir():
            raise ValueError("project must be an existing absolute directory")
        mode = args.get("mode", "review")
        if mode not in ("review", "plan", "edit"):
            raise ValueError("mode must be review, plan, or edit")
        thread = {
            "threadId": str(uuid.uuid4()),
            "project": str(project.resolve()),
            "mode": mode,
            "name": text_arg(args.get("name", "Delegated Codex task"), "name", 200),
            "timeoutSeconds": number(args.get("timeoutSeconds", 1800), "timeoutSeconds", 1, 86400),
            "skipGitRepoCheck": bool(args.get("skipGitRepoCheck", True)),
        }
        if "model" in args:
            thread["model"] = text_arg(args["model"], "model", 200)
        if "reasoningEffort" in args:
            effort = args["reasoningEffort"]
            if effort not in ("low", "medium", "high", "xhigh"):
                raise ValueError("reasoningEffort must be low, medium, high, or xhigh")
            thread["reasoningEffort"] = effort
        return launch(thread, args["message"], True)

    if name == "codex_threads":
        project_key = norm_path_key(Path(text_arg(args["project"], "project", 4096)).expanduser()) if "project" in args else None
        threads = []
        for path in ROOT.glob("*/thread.json"):
            thread = read_json(path)
            if project_key is None or norm_path_key(Path(thread["project"])) == project_key:
                item = snapshot(thread["threadId"])
                threads.append({
                    key: item.get(key)
                    for key in ("threadId", "codexThreadId", "turnId", "name", "project", "mode", "status", "running", "startedAt", "elapsedSeconds")
                })
        return {"threads": sorted(threads, key=lambda x: x["startedAt"], reverse=True)}

    if name == "codex_read_session":
        return read_codex_session(args)

    if name == "codex_resolve_project":
        return resolve_codex_project(args)

    directory = thread_dir(args["threadId"])
    if name == "codex_send":
        thread = read_json(directory / "thread.json")
        return launch(thread, args["message"], False)

    if name == "codex_stop":
        item = snapshot(args["threadId"])
        if item["running"]:
            cancel_file = directory / item["turnId"] / "cancel"
            cancel_file.touch()
            safe_chmod(cancel_file, 0o600)
            if item.get("orphaned"):
                pid = item.get("pid")
                if not item.get("pidStart") or process_start(pid) != item["pidStart"]:
                    raise ValueError("ORPHAN_IDENTITY_UNKNOWN: cannot safely stop the child; session remains locked until it exits")
                if IS_WINDOWS:
                    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=5)
                else:
                    try:
                        if os.getpgid(pid) != pid:
                            raise ValueError("ORPHAN_IDENTITY_UNKNOWN: child process group changed")
                        os.killpg(pid, signal.SIGTERM)
                        deadline = time.monotonic() + 5
                        while process_start(pid) == item["pidStart"] and time.monotonic() < deadline:
                            time.sleep(0.1)
                        if process_start(pid) == item["pidStart"] and os.getpgid(pid) == pid:
                            os.killpg(pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
        return {**snapshot(args["threadId"]), "cancelRequested": item["running"]}

    wait = number(args.get("waitSeconds", 0), "waitSeconds", 0, 50)
    deadline = time.monotonic() + wait
    while True:
        item = snapshot(args["threadId"])
        if not item["running"] or time.monotonic() >= deadline:
            return item
        time.sleep(min(0.4, max(0, deadline - time.monotonic())))


STRING = {"type": "string"}


def tool(name: str, description: str, properties: dict, required=()):
    return {
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": properties,
            "required": list(required),
            "additionalProperties": False,
        },
    }


TOOLS = [
    tool(
        "codex_new",
        "Start a persistent Codex CLI task in the background without GUI. review/plan are read-only; use edit only for authorized changes. Returns threadId immediately.",
        {
            "message": STRING,
            "project": {"type": "string", "description": "Existing absolute working directory"},
            "mode": {"type": "string", "enum": ["review", "plan", "edit"], "default": "review"},
            "name": STRING,
            "model": STRING,
            "reasoningEffort": {"type": "string", "enum": ["low", "medium", "high", "xhigh"]},
            "timeoutSeconds": {"type": "number", "minimum": 1, "maximum": 86400, "default": 1800},
            "skipGitRepoCheck": {"type": "boolean", "default": True},
        },
        ["message", "project"],
    ),
    tool(
        "codex_send",
        "Continue a bridge thread using codex exec resume with its saved context and sandbox mode. Rejects a running turn. Starts a new asynchronous turn.",
        {"threadId": STRING, "message": STRING},
        ["threadId", "message"],
    ),
    tool(
        "codex_threads",
        "List this bridge's persisted tasks and current states, optionally filtered by project.",
        {"project": STRING},
    ),
    tool(
        "codex_result",
        "Read current progress, result, recent tool activity, errors and usage. Optionally wait up to 50 seconds.",
        {
            "threadId": STRING,
            "waitSeconds": {"type": "number", "minimum": 0, "maximum": 50, "default": 0},
        },
        ["threadId"],
    ),
    tool(
        "codex_stop",
        "Request cancellation of a running bridge task. Keeps its transcript so it can be inspected or resumed.",
        {"threadId": STRING},
        ["threadId"],
    ),
    tool(
        "codex_read_session",
        "Read-only lookup of local Codex CLI and Desktop App sessions from ~/.codex/state_5.sqlite and rollout JSONL files. Returns recent visible user and assistant messages without reasoning blocks.",
        {
            "sessionId": STRING,
            "title": STRING,
            "project": STRING,
            "limit": {"type": "number", "minimum": 1, "maximum": 100, "default": 20},
            "listOnly": {"type": "boolean", "default": False},
        },
    ),
    tool(
        "codex_resolve_project",
        "Map an existing absolute working directory (following symlinks) to the exact Codex Desktop App project name from ~/.codex/state_5.sqlite so messages are never sent to the wrong project.",
        {
            "directory": {"type": "string", "description": "Existing absolute working directory"},
        },
        ["directory"],
    ),
]


def serve() -> None:
    for line in sys.stdin:
        request = None
        try:
            request = json.loads(line)
            if not isinstance(request, dict):
                raise ValueError("JSON-RPC request must be an object")
            if "id" not in request:
                continue
            method = request.get("method")
            if method == "initialize":
                version = request.get("params", {}).get("protocolVersion")
                result = {
                    "protocolVersion": version if version in ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25") else "2025-06-18",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "codex-bridge", "version": "1.1.0"},
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                try:
                    params = request.get("params", {})
                    payload = call_tool(params.get("name"), params.get("arguments", {}))
                    result = {
                        "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
                        "structuredContent": payload,
                        "isError": False,
                    }
                except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as error:
                    result = {"content": [{"type": "text", "text": str(error)}], "isError": True}
            else:
                print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "error": {"code": -32601, "message": "Unknown method"}}), flush=True)
                continue
            response = {"jsonrpc": "2.0", "id": request["id"], "result": result}
        except (ValueError, TypeError, AttributeError) as error:
            response = {
                "jsonrpc": "2.0",
                "id": request.get("id") if isinstance(request, dict) else None,
                "error": {"code": -32700, "message": str(error)},
            }
        print(json.dumps(response, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    if not IS_WINDOWS:
        os.umask(0o077)
    ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    if len(sys.argv) > 1 and sys.argv[1] == "_worker":
        worker(sys.argv[2], sys.argv[3], int(sys.argv[4]))
    elif len(sys.argv) > 2 and sys.argv[1] == "call":
        try:
            arguments = json.loads(sys.argv[3] if len(sys.argv) > 3 else sys.stdin.read())
            print(json.dumps(call_tool(sys.argv[2], arguments), ensure_ascii=False, indent=2))
        except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as error:
            print(json.dumps({"error": str(error)}, ensure_ascii=False))
            sys.exit(1)
    else:
        serve()
