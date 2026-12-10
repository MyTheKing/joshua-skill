#!/usr/bin/env python3
"""Run offline workflow installation and MCP checks without touching the current setup."""

import json
from pathlib import Path
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4


ROOT = Path(__file__).resolve().parent
SKILL = "codex-gemini-workflow"


def python(*args, **kwargs):
    return subprocess.run([sys.executable, "-B", *map(str, args)], capture_output=True,
                          encoding="utf-8", timeout=10, **kwargs)


with TemporaryDirectory(prefix="codex-gemini-check-") as temp:
    home = Path(temp)
    protected = {home / "AGENTS.md": b"existing rules\n", home / "config.toml": b"# existing config\n"}
    for path, content in protected.items():
        path.write_bytes(content)
    install = [ROOT / "install.py", "--codex-home", home]
    python(*install, check=True)
    assert not (home / "skills").exists()
    python(*install, "--apply", check=True)
    python(*install, "--apply", check=True)
    skill = home / "skills" / SKILL
    server = skill / "scripts" / "server.py"
    requests = [
        {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list"},
        {"id": 3, "method": "tools/call", "params": {"name": "submit_task", "arguments": {}}},
    ]
    wire = "".join(json.dumps({"jsonrpc": "2.0", **row}) + "\n" for row in requests)
    transport_result = python(server, input=wire, check=True)
    init, listing, invalid = [json.loads(line)["result"] for line in transport_result.stdout.splitlines()]
    assert init["protocolVersion"] == "2025-06-18"
    assert [tool["name"] for tool in listing["tools"]] == ["submit_task", "read_result"]
    assert invalid["isError"] is True

    module = runpy.run_path(str(server))
    submit, read = module["submit_task"], module["read_result"]
    project_id, conversation_id = str(uuid4()), str(uuid4())
    live = {"id": conversation_id, "metadata": {"projectId": project_id}, "state": {"runState": "RUN_STATE_IDLE"}}
    transcript = {"partial_record": False, "messages": []}

    def fake_bridge(script, directory, *arguments, message=None):
        assert directory == home
        if arguments[0] == "new":
            assert arguments[1:3] == ("--project-id", project_id)
            expected = "回传响应式规格，必要时可将验证子任务派给 Codex"
            assert message.count("task_id=") == 1 and message.split("\n", 1)[1] == expected + "\n\n" + module["RECEIPT_NOTE"]
            transcript["messages"].extend([
                {"role": "assistant", "truncated": False, "text": "旧回执"},
                {"role": "user", "truncated": False, "text": message},
                {"role": "assistant", "truncated": False, "text": "本轮设计回执"},
                {"role": "user", "truncated": False, "text": "后续问题"},
                {"role": "assistant", "truncated": False, "text": "后续回执"},
            ])
            return {"result": {"conversation": live}}
        if arguments[0] == "status":
            return {"result": live}
        assert script.name == "read_transcript.py"
        return transcript

    with patch.dict(read.__globals__, transport=lambda directory: (home, home, project_id), run_script=fake_bridge):
        marker = f"origin=codex; role=gemini-helper; hop=1; task_id={uuid4()}"
        receipt = submit(str(home), "设计任务", marker + "\n\ntask_id=" + str(uuid4())
                         + "\n回传响应式规格，必要时可将验证子任务派给 Codex")
        task_id = receipt["task_id"]
        assert read(str(home), conversation_id, task_id)["reply"] == "本轮设计回执"
        assert not read(str(home), conversation_id, str(uuid4()))["ready"]
        transcript["messages"][1]["text"] = f"origin=codex; role=gemini-helper; hop=1; task_id={task_id}\n旧派单"
        assert read(str(home), conversation_id, task_id)["reply"] == "本轮设计回执"
        transcript["partial_record"] = True
        assert not read(str(home), conversation_id, task_id)["ready"]
        live["metadata"]["projectId"] = str(uuid4())
        try:
            read(str(home), conversation_id, task_id)
        except ValueError as error:
            assert "outside the verified" in str(error)
        else:
            raise AssertionError("A conversation from another project was accepted")

    modified = b"locally changed\n"
    (skill / "SKILL.md").write_bytes(modified)
    conflict = python(*install, "--apply")
    assert conflict.returncode != 0 and (skill / "SKILL.md").read_bytes() == modified
    assert all(path.read_bytes() == content for path, content in protected.items())

print("Passed: installation, conflict protection, MCP handshake, project scope and reply matching.")
