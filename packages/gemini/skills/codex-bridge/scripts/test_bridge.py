#!/usr/bin/env python3
"""Cross-platform unit tests for codex-bridge server and installer."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import stat
import subprocess
import sys
import tempfile
import textwrap
import unittest

SCRIPT_DIR = Path(__file__).resolve().parent
SERVER = SCRIPT_DIR / "server.py"


def make_fake_codex(directory: Path) -> Path:
    body = textwrap.dedent(
        """\
        import json, os, sys, time

        args = sys.argv[1:]
        prompt = sys.stdin.read()
        out_path = None
        if "-o" in args:
            out_path = args[args.index("-o") + 1]

        is_resume = len(args) >= 2 and args[0] == "exec" and args[1] == "resume"
        codex_tid = args[-2] if is_resume else "01999999-aaaa-7bbb-8ccc-1234567890ab"

        print(json.dumps({"type": "thread.started", "thread_id": codex_tid}), flush=True)
        print(json.dumps({"type": "item.completed", "item": {"id": "w0", "type": "error", "message": "non-fatal config warning"}}), flush=True)
        print(json.dumps({"type": "turn.started"}), flush=True)

        if "SLEEP_FOREVER" in prompt:
            time.sleep(30)
            sys.exit(0)

        if "FORCE_FAIL" in prompt:
            print(json.dumps({"type": "error", "message": "model_not_found"}), flush=True)
            print(json.dumps({"type": "turn.failed", "error": {"message": "model_not_found"}}), flush=True)
            sys.exit(1)

        print(json.dumps({"type": "item.completed", "item": {"id": "r1", "type": "reasoning", "text": "SECRET_PRIVATE_THINKING"}}), flush=True)
        print(json.dumps({"type": "item.completed", "item": {"id": "c1", "type": "command_execution", "command": "ls"}}), flush=True)
        reply = f"RESUMED:{codex_tid}" if is_resume else f"OK:DEPTH={os.environ.get('CODEX_BRIDGE_DELEGATION_DEPTH')}"
        print(json.dumps({"type": "item.completed", "item": {"id": "m1", "type": "agent_message", "text": reply}}), flush=True)
        if out_path:
            with open(out_path, "w", encoding="utf-8") as fh:
                fh.write(reply)
        print(json.dumps({"type": "turn.completed", "usage": {"input_tokens": 10, "output_tokens": 5}}), flush=True)
        """
    )
    if os.name == "nt":
        py_file = directory / "fake_codex.py"
        py_file.write_text(body, encoding="utf-8")
        cmd = directory / "fake-codex.cmd"
        cmd.write_text(f'@"{sys.executable}" "{py_file}" %*\r\n', encoding="utf-8")
        return cmd

    script = directory / "fake-codex"
    script.write_text(f"#!{sys.executable}\n" + body, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return script


class CodexBridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.state = self.base / "state"
        self.project = self.base / "proj"
        self.project.mkdir()
        self.codex_home = self.base / "codex_home"
        self.codex_home.mkdir()
        self.fake_codex = make_fake_codex(self.base)
        self.env = {
            **os.environ,
            "CODEX_BRIDGE_STATE": str(self.state),
            "CODEX_BRIDGE_EXECUTABLE": str(self.fake_codex),
            "CODEX_HOME": str(self.codex_home),
            "CODEX_BRIDGE_DELEGATION_DEPTH": "0",
        }

    def tearDown(self):
        self.tmp.cleanup()

    def cli_call(self, tool: str, args: dict, env: dict | None = None):
        proc = subprocess.run(
            [sys.executable, str(SERVER), "call", tool],
            input=json.dumps(args),
            capture_output=True,
            text=True,
            env=env or self.env,
            timeout=15,
        )
        return proc.returncode, json.loads(proc.stdout)

    def test_new_result_send_threads_and_redaction(self):
        code, created = self.cli_call(
            "codex_new",
            {"message": "Inspect repo", "project": str(self.project), "mode": "review", "name": "Test review"},
        )
        self.assertEqual(code, 0)
        tid = created["threadId"]

        code, res = self.cli_call("codex_result", {"threadId": tid, "waitSeconds": 10})
        self.assertEqual(code, 0)
        self.assertEqual(res["status"], "completed")
        self.assertFalse(res["running"])
        self.assertEqual(res["result"], "OK:DEPTH=1")
        self.assertNotIn("SECRET_PRIVATE_THINKING", json.dumps(res))
        self.assertEqual(res["recentTools"], ["command_execution"])
        self.assertEqual(res["codexThreadId"], "01999999-aaaa-7bbb-8ccc-1234567890ab")

        code, _ = self.cli_call("codex_send", {"threadId": tid, "message": "Follow-up"})
        self.assertEqual(code, 0)
        code, res2 = self.cli_call("codex_result", {"threadId": tid, "waitSeconds": 10})
        self.assertEqual(code, 0)
        self.assertEqual(res2["status"], "completed")
        self.assertEqual(res2["result"], "RESUMED:01999999-aaaa-7bbb-8ccc-1234567890ab")

        code, listed = self.cli_call("codex_threads", {"project": str(self.project)})
        self.assertEqual(code, 0)
        self.assertEqual(len(listed["threads"]), 1)

    def test_stop_and_turn_running_lock(self):
        code, created = self.cli_call("codex_new", {"message": "SLEEP_FOREVER", "project": str(self.project)})
        self.assertEqual(code, 0)
        tid = created["threadId"]

        code, err = self.cli_call("codex_send", {"threadId": tid, "message": "concurrent"})
        self.assertEqual(code, 1)
        self.assertIn("TURN_RUNNING", err["error"])

        code, stopped = self.cli_call("codex_stop", {"threadId": tid})
        self.assertEqual(code, 0)
        self.assertTrue(stopped["cancelRequested"])

        code, final = self.cli_call("codex_result", {"threadId": tid, "waitSeconds": 10})
        self.assertEqual(code, 0)
        self.assertEqual(final["status"], "cancelled")

    def test_failure_and_recursion_guard(self):
        code, created = self.cli_call("codex_new", {"message": "FORCE_FAIL", "project": str(self.project)})
        self.assertEqual(code, 0)
        code, final = self.cli_call("codex_result", {"threadId": created["threadId"], "waitSeconds": 10})
        self.assertEqual(code, 0)
        self.assertEqual(final["status"], "failed")

        nested_env = {**self.env, "CODEX_BRIDGE_DELEGATION_DEPTH": "1"}
        code, blocked = self.cli_call("codex_new", {"message": "hi", "project": str(self.project)}, env=nested_env)
        self.assertEqual(code, 1)
        self.assertIn("RECURSION_BLOCKED", blocked["error"])

    def test_read_session_and_resolve_project(self):
        rollout = self.codex_home / "rollout-1.jsonl"
        rollout.write_text(
            "\n".join(
                [
                    json.dumps({"type": "response_item", "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Hello Codex"}]}}),
                    json.dumps({"type": "response_item", "payload": {"type": "reasoning", "summary": [{"text": "PRIVATE"}]}}),
                    json.dumps({"type": "response_item", "payload": {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "Hello Back"}]}}),
                ]
            ) + "\n",
            encoding="utf-8",
        )
        db = self.codex_home / "state_5.sqlite"
        conn = sqlite3.connect(db)
        conn.execute("CREATE TABLE threads (id TEXT, title TEXT, name TEXT, cwd TEXT, rollout_path TEXT, source TEXT, model TEXT, updated_at INTEGER, created_at INTEGER, archived INTEGER)")
        conn.execute("INSERT INTO threads VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", ("01a2-test-1", "Bridge Test", None, str(self.project), str(rollout), "vscode", "gpt-6.2-sol", 1000, 900, 0))
        conn.execute("CREATE TABLE projects (id TEXT, name TEXT, position INTEGER)")
        conn.execute("CREATE TABLE project_roots (project_id TEXT, position INTEGER, path TEXT)")
        conn.execute("INSERT INTO projects VALUES ('p1', 'MyProj', 0)")
        conn.execute("INSERT INTO project_roots VALUES ('p1', 0, ?)", (str(self.project),))
        conn.commit()
        conn.close()

        code, read = self.cli_call("codex_read_session", {"title": "Bridge Test"})
        self.assertEqual(code, 0)
        self.assertEqual(len(read["messages"]), 2)
        self.assertNotIn("PRIVATE", json.dumps(read))

        code, resolved = self.cli_call("codex_resolve_project", {"directory": str(self.project)})
        self.assertEqual(code, 0)
        self.assertTrue(resolved["matched"])
        self.assertEqual(resolved["projectName"], "MyProj")

    def test_mcp_stdio(self):
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        ]
        proc = subprocess.run(
            [sys.executable, str(SERVER)],
            input="\n".join(json.dumps(r) for r in requests) + "\n",
            capture_output=True,
            text=True,
            env=self.env,
            timeout=10,
        )
        self.assertEqual(proc.returncode, 0)
        responses = [json.loads(line) for line in proc.stdout.strip().splitlines()]
        self.assertEqual(len(responses[1]["result"]["tools"]), 7)

if __name__ == "__main__":
    unittest.main()
