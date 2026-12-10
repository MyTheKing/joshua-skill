#!/usr/bin/env python3
"""Codex stdio MCP for scoped Gemini task submission and reply collection."""

import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
from uuid import UUID, uuid4


NAME = "codex_gemini_workflow"
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
PREFIX = "task_id="
LEGACY_PREFIX = "origin=codex; role=gemini-helper; hop=1; task_id="
TASK_HEADER = re.compile(
    r"\A(?:(?:origin=codex; role=gemini-helper; hop=\d+; )?task_id="
    r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}[ \t]*(?:\r?\n[ \t\r\n]*|$))+",
    re.IGNORECASE,
)
RECEIPT_NOTE = "工作完成后，用不超过 300 个字符的最终回复列出交付、验证结果和阻塞，便于上游收回完整回执。"


def transport(workdir):
    default_home = Path.home() / ".codex"
    configured_home = Path(os.environ.get("CODEX_HOME") or default_home).expanduser()
    for skills in (Path(__file__).resolve().parents[2], configured_home / "skills", default_home / "skills"):
        scripts = skills / "gemini-read-write" / "scripts"
        bridge = scripts / "bridge.py"
        if bridge.is_file():
            helpers = runpy.run_path(str(bridge))
            directory = helpers["resolve_workdir"](workdir)
            return scripts, directory, helpers["project_for_directory"](directory)
    raise ValueError("Install the gemini-read-write transport first.")


def run_script(script, directory, *arguments, message=None):
    process = subprocess.run(
        [sys.executable, "-B", str(script), *arguments], cwd=directory, input=message,
        encoding="utf-8", capture_output=True, timeout=42, check=False,
    )
    if process.returncode:
        detail = process.stderr.strip()
        if not detail and process.stdout.strip():
            detail = json.loads(process.stdout).get("error")
        raise ValueError(detail or f"Transport exited with status {process.returncode}.")
    return json.loads(process.stdout)


def submit_task(workdir, title, message):
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 120 or "\0" in title:
        raise ValueError("Provide a nonempty title up to 120 characters without NUL.")
    if not isinstance(message, str) or not message.strip() or "\0" in message:
        raise ValueError("Provide a nonempty task brief without NUL.")
    message = TASK_HEADER.sub("", message)
    if not message.strip():
        raise ValueError("Provide a task brief in addition to any task marker.")
    task_id = str(uuid4())
    brief = f"{PREFIX}{task_id}\n{message.rstrip()}\n\n{RECEIPT_NOTE}"
    if len(json.dumps(brief)) > 100_000:
        raise ValueError("The task brief exceeds the local bridge message limit.")
    scripts, directory, project_id = transport(workdir)
    result = run_script(
        scripts / "bridge.py", directory, "new", "--project-id", project_id,
        f"--title={title.strip()}", "--with-message", message=brief,
    )["result"]
    conversation = result.get("conversation", result)
    conversation_id = conversation.get("id") or conversation.get("conversationId")
    metadata = conversation.get("metadata") or {}
    if not conversation_id or metadata.get("projectId") != project_id or metadata.get("environmentId"):
        raise ValueError(f"Submission receipt could not verify the project. Check task {task_id} before retrying.")
    return {"conversation_id": str(UUID(conversation_id)), "project_id": project_id, "task_id": task_id}


def read_result(workdir, conversation_id, task_id):
    conversation_id, task_id = str(UUID(conversation_id)), str(UUID(task_id))
    scripts, directory, project_id = transport(workdir)
    conversation = run_script(scripts / "bridge.py", directory, "status", conversation_id)["result"]
    metadata = conversation.get("metadata", {})
    if (conversation.get("id") != conversation_id or metadata.get("projectId") != project_id
            or metadata.get("environmentId")):
        raise ValueError("Conversation is outside the verified Antigravity project or uses an unverified environment.")
    state = conversation.get("state", {}).get("runState")
    result = {"conversation_id": conversation_id, "task_id": task_id, "state": state, "ready": False}
    if state != "RUN_STATE_IDLE":
        return result

    try:
        transcript = run_script(scripts / "read_transcript.py", directory, conversation_id, "--limit", "40")
    except ValueError as error:
        if "No such file or directory" not in str(error):
            raise
        return result | {"pending": "transcript_not_available"}
    messages = transcript["messages"]
    # ponytail: collect recent turns in dedicated task chats. Increase this limit only if those chats grow.
    markers = tuple(f"{prefix}{task_id}\n" for prefix in (PREFIX, LEGACY_PREFIX))
    for index, entry in enumerate(messages):
        if entry["role"] == "user" and entry["text"].startswith(markers):
            break
    else:
        return result | {"pending": "task_marker_not_found"}
    replies = []
    for entry in messages[index + 1:]:
        if entry["role"] == "user":
            break
        replies.append(entry)
    if transcript["partial_record"] or any(entry["truncated"] for entry in replies):
        return result | {"pending": "transcript_partial_or_truncated"}
    if not replies:
        return result | {"pending": "reply_not_available"}
    return result | {"ready": True, "reply": "\n\n".join(entry["text"] for entry in replies)}


TOOLS = {
    "submit_task": (submit_task, "Create a visible Gemini helper chat for an authorized task.",
                    {"workdir": "Actual absolute Antigravity project directory.",
                     "title": "Visible task title.", "message": "Scoped task brief with expected deliverable."}, False),
    "read_result": (read_result, "Read the completed reply for the specific submitted task.",
                    {"workdir": "Same absolute project directory used for submission.",
                     "conversation_id": "Conversation UUID from the submission receipt.",
                     "task_id": "Task UUID from the submission receipt."}, True),
}


def dispatch(method, params):
    if method == "initialize":
        requested = params.get("protocolVersion")
        return {
            "protocolVersion": requested if requested in PROTOCOLS else PROTOCOLS[0],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": NAME, "version": "1.0.0"},
        }
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [
            {"name": name, "description": description, "annotations": {"readOnlyHint": read_only},
             "inputSchema": {"type": "object", "required": list(fields), "additionalProperties": False,
                             "properties": {key: {"type": "string", "description": value}
                                            for key, value in fields.items()}}}
            for name, (_, description, fields, read_only) in TOOLS.items()
        ]}
    tool = TOOLS.get(params.get("name"))
    if tool is None:
        raise ValueError("Unknown tool.")
    try:
        result = tool[0](**params.get("arguments", {}))
        content = {"type": "text", "text": json.dumps(result, ensure_ascii=False)}
        return {"content": [content], "structuredContent": result}
    except (OSError, ValueError, KeyError, AttributeError, TypeError, subprocess.TimeoutExpired) as error:
        return {"isError": True, "content": [{"type": "text", "text": str(error)}]}


def handle(line):
    response = {"jsonrpc": "2.0", "id": None}
    try:
        request = json.loads(line)
    except ValueError:
        return response | {"error": {"code": -32700, "message": "Invalid JSON."}}
    if not isinstance(request, dict) or request.get("jsonrpc") != "2.0" or not isinstance(request.get("method"), str):
        return response | {"error": {"code": -32600, "message": "Invalid request."}}
    if "id" not in request:
        return None
    response["id"] = request["id"]
    method = request["method"]
    if method not in {"initialize", "ping", "tools/list", "tools/call"}:
        return response | {"error": {"code": -32601, "message": "Method not found."}}
    params = request.get("params", {})
    try:
        if not isinstance(params, dict):
            raise TypeError("Params must be an object.")
        return response | {"result": dispatch(method, params)}
    except (TypeError, ValueError) as error:
        return response | {"error": {"code": -32602, "message": str(error)}}


if __name__ == "__main__":
    for line in sys.stdin.buffer:
        response = handle(line)
        if response is not None:
            sys.stdout.buffer.write(json.dumps(response, ensure_ascii=False).encode("utf-8") + b"\n")
            sys.stdout.buffer.flush()
