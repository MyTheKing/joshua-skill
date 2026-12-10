#!/usr/bin/env python3
"""Check the shipped Codex → Antigravity bridge using an isolated local Sidecar."""

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
from uuid import uuid4


SOURCE = Path(__file__).resolve().parent / "desktop" / "bundle" / "codex-to-gemini"


def wire(identifier, method, **params):
    return json.dumps({"jsonrpc": "2.0", "id": identifier, "method": method, "params": params})


def log_row(kind, source, text, **extra):
    return json.dumps({"type": kind, "source": source, "status": "DONE", "content": text, **extra}) + "\n"


def check():
    project_id = str(uuid4())
    conversation_id = str(uuid4())
    conversation = {
        "id": conversation_id,
        "metadata": {"projectId": project_id},
        "state": {"runState": "RUN_STATE_IDLE"},
    }
    created = []

    class ConversationAPI(BaseHTTPRequestHandler):
        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            assert self.headers["x-antigravity-csrf-token"] == "isolated-test"
            if self.path.endswith("/CreateConversation"):
                assert request["projectId"] == project_id
                created.append(request)
            else:
                assert self.path.endswith("/GetConversation"), self.path
                assert request == {"conversationId": conversation_id}
            payload = json.dumps({"conversation": conversation}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_):
            pass

    with TemporaryDirectory(prefix="gga-", dir="/tmp") as directory, HTTPServer(
        ("127.0.0.1", 0), ConversationAPI
    ) as api:
        home = Path(directory) / "拥有空格和中文的超长用户主目录 供桌面协作安装验证"
        home.mkdir()
        endpoint = home / ".gemini/antigravity/sidecar_data/codex-conversation-bridge/data/bridge.sock"
        assert len(os.fsencode(endpoint)) > 104
        workdir = home / "协作 demo"
        workdir.mkdir()
        installed = home / "installed"
        shutil.copytree(SOURCE, installed)
        env = os.environ | {
            "HOME": str(home),
            "USERPROFILE": str(home),
            "ANTIGRAVITY_LS_ADDRESS": f"127.0.0.1:{api.server_port}",
            "ANTIGRAVITY_CSRF_TOKEN": "isolated-test",
        }
        python = [sys.executable, "-B"]
        bridge = [*python, str(installed / "bridge.py")]
        server = [*python, str(installed / "server.py")]

        def probe():
            return subprocess.run([*bridge, "check"], env=env, cwd=home, capture_output=True, timeout=4)

        def exchange(*messages):
            result = subprocess.run(
                server, env=env, cwd=home, input="\n".join(messages),
                capture_output=True, encoding="utf-8", timeout=10, check=True,
            )
            return [json.loads(line)["result"] for line in result.stdout.splitlines()]

        projects = home / ".gemini" / "config" / "projects"
        projects.mkdir(parents=True)
        project = {"id": project_id, "projectResources": {"resources": [{"folderUri": workdir.as_uri()}]}}
        (projects / f"{project_id}.json").write_text(json.dumps(project), encoding="utf-8")
        unavailable = probe()
        assert unavailable.returncode and b"not listening" in unavailable.stderr

        worker = threading.Thread(target=api.serve_forever)
        worker.start()
        try:
            with subprocess.Popen([*bridge, "serve"], env=env, cwd=home, stderr=subprocess.PIPE) as sidecar:
                try:
                    for _ in range(80):
                        if probe().returncode == 0:
                            break
                        if sidecar.poll() is not None:
                            raise AssertionError(sidecar.stderr.read().decode())
                        time.sleep(0.025)
                    else:
                        raise AssertionError("Isolated Sidecar did not listen")

                    init, tools, submission = exchange(
                        wire(1, "initialize", protocolVersion="2025-06-18"),
                        wire(2, "tools/list"),
                        wire(3, "tools/call", name="submit_task", arguments={
                            "workdir": str(workdir), "title": "界面检查", "message": "检查窄屏报名表。",
                        }),
                    )
                    assert init["protocolVersion"] == "2025-06-18"
                    assert [tool["name"] for tool in tools["tools"]] == ["submit_task", "read_result"]
                    receipt = submission["structuredContent"]
                    assert receipt["project_id"] == project_id and receipt["conversation_id"] == conversation_id
                    brief = created[0]["prompt"][0]["text"]
                    assert brief.startswith(f"task_id={receipt['task_id']}\n检查窄屏报名表。")

                    query = wire(4, "tools/call", name="read_result", arguments={
                        "workdir": str(workdir), "conversation_id": conversation_id,
                        "task_id": receipt["task_id"],
                    })
                    assert exchange(query)[0]["structuredContent"]["pending"] == "transcript_not_available"
                    path = (home / ".gemini" / "antigravity" / "brain" / conversation_id
                            / ".system_generated" / "logs" / "transcript.jsonl")
                    path.parent.mkdir(parents=True)
                    path.write_text(
                        log_row("PLANNER_RESPONSE", "MODEL", "旧回执")
                        + log_row("USER_INPUT", "USER_EXPLICIT", brief)
                        + log_row("PLANNER_RESPONSE", "MODEL", "内部工具记录", tool_calls=[{"name": "read"}])
                        + log_row("PLANNER_RESPONSE", "MODEL", "本轮回执")
                        + log_row("USER_INPUT", "USER_EXPLICIT", "后续需求")
                        + log_row("PLANNER_RESPONSE", "MODEL", "后续回执"),
                        encoding="utf-8",
                    )
                    assert exchange(query)[0]["structuredContent"]["reply"] == "本轮回执"
                    conversation["state"]["runState"] = "RUN_STATE_RUNNING"
                    assert exchange(query)[0]["structuredContent"]["ready"] is False
                    conversation["metadata"]["projectId"] = str(uuid4())
                    assert exchange(query)[0]["isError"]
                    assert len(created) == 1
                finally:
                    sidecar.terminate()
                    sidecar.wait(timeout=5)
        finally:
            api.shutdown()
            worker.join(timeout=5)
        assert probe().returncode

    print("PASS: packaged Antigravity Sidecar, MCP handshake, project isolation, and scoped task receipt")


if __name__ == "__main__":
    if not hasattr(socket, "AF_UNIX") or not hasattr(os, "getuid"):
        sys.exit("The packaged Antigravity Sidecar needs Unix sockets and user ownership checks.")
    check()
