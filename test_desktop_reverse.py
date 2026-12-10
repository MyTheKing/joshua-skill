"""Isolated checks for the visible Antigravity-to-Codex desktop bridge."""

import datetime
import http.server
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import subprocess
import tempfile
import threading
import uuid

REPO = Path(__file__).resolve().parent
BRIDGE = REPO / "desktop" / "bundle" / "gemini-to-codex"


def packet(id_, method, params):
    return {"jsonrpc": "2.0", "id": id_, "method": method, "params": params}


def tool(id_, name, **arguments):
    return packet(id_, "tools/call", {"name": name, "arguments": arguments})


def requests(node, environment, *commands):
    result = subprocess.run(
        [node, str(BRIDGE / "server.mjs")],
        env=environment,
        input="\n".join(map(json.dumps, commands)) + "\n",
        capture_output=True,
        text=True,
        check=True,
        timeout=15,
    )
    return [json.loads(line)["result"] for line in result.stdout.splitlines()]


def content(result):
    return json.loads(result["content"][0]["text"])


def rollout(kind, **fields):
    return {"type": "event_msg", "payload": {"type": kind, **fields}}


def main():
    node = shutil.which("node")
    if not node or int(subprocess.check_output([node, "-p", "process.versions.node.split('.')[0]"])) < 22:
        print("SKIP: Node.js 22+ not available")
        return

    subprocess.run(
        [node, "--input-type=module", "-e", """
import assert from 'node:assert/strict';
import { pathToFileURL } from 'node:url';
const bridge = pathToFileURL(process.argv[1] + '/').href;
const { typeAndSend, resolveSidebarId, listSidebarThreads, newConversationInProject, openThread, DELAY } = await import(bridge + 'lib/ui.mjs');
const { localDebuggerUrl } = await import(bridge + 'lib/cdp.mjs');
const dom = { evaluate: (source) => Function('document', 'return ' + source)(document) };
let ids = ['sidebar-id', 'unrelated'];
const document = {
  querySelectorAll(selector) {
    if (selector.includes('project-id')) return ids.map(id => ({getAttribute: () => id}));
    return [{getAttribute: key => key.endsWith('-id') ? 'local:test' : null,
      matches: selector => selector.includes('[data-app-action-sidebar-thread-active="true"]')}];
  },
};
assert.equal(await resolveSidebarId(dom, 'storage-id', ['sidebar-id']), 'sidebar-id');
ids.push('storage-id');
await assert.rejects(resolveSidebarId(dom, 'storage-id', ['sidebar-id']), {code: 'PROJECT_NOT_FOUND'});
assert.equal((await listSidebarThreads(dom))[0].selected, true);
DELAY.newConversation = DELAY.openThread = 0;
const projectSelector = '[data-app-action-sidebar-project-id="sidebar-id"]';
const threadSelector = '[data-app-action-sidebar-thread-id="local:test"]';
const listSelector = '[data-app-action-sidebar-project-list-id="sidebar-id"]';
let selected = true;
let canSwitch = true;
const thread = {
  getAttribute: key => key.endsWith('-id') ? 'local:test' : null,
  matches: selector => selected && selector.includes('-active'),
  click: () => { selected = canSwitch; },
};
let projectClicks = 0;
const projectRow = {
  getAttribute: key => key.endsWith('-collapsed') ? 'false' : null,
  click: () => { projectClicks++; },
  querySelectorAll: () => [{
  getAttribute: () => 'Start new chat in Project',
  getBoundingClientRect: () => ({ width: 100 }), click: () => { selected = false; },
}] };
document.querySelectorAll = () => [thread];
document.querySelector = selector => {
  if (selector === projectSelector) return projectRow;
  if (selector === listSelector + ' ' + threadSelector) return thread;
  if (selector.includes('thread-active')) return selected ? thread : null;
  return null;
};
await newConversationInProject(dom, 'Project', 'sidebar-id');
assert.equal(selected, false);
await openThread(dom, 'test', 'sidebar-id', true);
assert.equal(selected, true);
await assert.rejects(openThread(dom, 'test', 'different-project', true), {code: 'ELEMENT_NOT_FOUND'});
canSwitch = false;
await assert.rejects(openThread(dom, 'test', 'sidebar-id', true), {code: 'ELEMENT_NOT_FOUND'});
document.querySelectorAll = selector => selector === '[data-app-action-sidebar-project-id]' ? [projectRow] : [];
await assert.rejects(openThread(dom, 'absent', 'sidebar-id', true), error =>
  error.code === 'ELEMENT_NOT_FOUND' && error.details.layout.projectVisible
  && error.details.layout.projectCollapsed === 'false' && !error.details.layout.target.length);
assert.equal(projectClicks, 0);
DELAY.beforeInsert = 0;
let reads = 0;
let inserted = false;
const composer = {
  async evaluate() { return reads++ === 0 ? 'focused' : '用户草稿'; },
  async insertText() { inserted = true; },
};
await assert.rejects(typeAndSend(composer, '派单'), (error) => error.code === 'TURN_RUNNING');
assert.equal(inserted, false);
assert.throws(() => localDebuggerUrl('ws://192.0.2.5:9229/devtools/page/abcd', 9229),
  (error) => error.code === 'NO_TARGET');
assert.equal(localDebuggerUrl('ws://localhost:9229/devtools/page/abcd', 9229),
  'ws://127.0.0.1:9229/devtools/page/abcd');
""", str(BRIDGE)],
        check=True,
        timeout=15,
    )

    with tempfile.TemporaryDirectory(prefix="codex-visible-desktop-") as tmp:
        home = Path(tmp) / "home"
        home.mkdir()
        project = Path(tmp) / "业务 项目"
        project.mkdir()
        other = Path(tmp) / "another"
        other.mkdir()
        id_, receipt = (str(uuid.uuid4()) for _ in range(2))
        state_file = home / ".codex-global-state.json"
        state = {
            "local-projects": {"project": {"id": "project", "name": "示例项目", "rootPaths": [str(project)]}},
            "thread-project-assignments": {id_: {"projectId": "project"}},
        }
        state_file.write_text(json.dumps(state), encoding="utf-8")
        # An older app-server database can be present before the projects migration.
        database = home / "state_5.sqlite"
        with sqlite3.connect(database) as db:
            db.execute("CREATE TABLE pre_projects_migration (id INTEGER)")
        today = datetime.date.today().strftime("%Y/%m/%d")
        sessions = home / "sessions" / today
        sessions.mkdir(parents=True)
        rows = [
            {"type": "session_meta", "payload": {"cwd": str(project)}},
            rollout("task_started", turn_id="old"),
            rollout("task_complete", turn_id="old", last_agent_message="previous answer"),
            rollout("task_started", turn_id="this"),
            {"type": "response_item", "payload": {"type": "message", "role": "user",
                "content": [{"type": "input_text", "text": f"新任务\n\n[team-desktop-dispatch:{receipt}]"}]}},
            rollout("task_complete", turn_id="this", last_agent_message="本轮回执"),
            rollout("task_started", turn_id="later"),
            rollout("task_complete", turn_id="later", last_agent_message="next answer"),
        ]
        (sessions / f"rollout-2026-01-01T00-00-00-{id_}.jsonl").write_text(
            "\n".join(map(json.dumps, rows)) + "\n", encoding="utf-8"
        )
        # A child agent inherits the dispatch marker, but its later activity is not a desktop receipt.
        child = str(uuid.uuid4())
        child_log = sessions / f"rollout-2026-01-01T00-00-00-{child}.jsonl"
        child_rows = [{"type": "session_meta", "payload": {"cwd": str(project), "parent_thread_id": id_}},
                      *rows[1:]]
        child_log.write_text("\n".join(map(json.dumps, child_rows)) + "\n")
        os.utime(child_log, (child_log.stat().st_mtime + 2,) * 2)
        with socket.socket() as port:
            port.bind(("127.0.0.1", 0))
            environment = {**os.environ, "CODEX_HOME": str(home), "CODEX_DEBUG_PORT": str(port.getsockname()[1])}
        result = requests(
            node, environment,
            packet(1, "initialize", {"protocolVersion": "2025-06-18"}),
            packet(2, "tools/list", {}),
            tool(3, "codex_desktop_status"),
            tool(4, "codex_resolve_project", directory=str(project)),
            tool(5, "codex_resolve_project", directory=str(other)),
            tool(6, "codex_result", directory=str(project), threadId=id_, dispatchId=receipt),
            tool(7, "codex_result", directory=str(project), dispatchId=receipt),
            tool(8, "codex_result", directory=str(project), threadId=id_, dispatchId=str(uuid.uuid4())),
            tool(9, "codex_new", directory=str(other), message="没有可匹配的另一个项目"),
        )
        assert result[0]["serverInfo"]["name"] == "team-codex-desktop"
        assert {tool_info["name"] for tool_info in result[1]["tools"]} == {
            "codex_desktop_status", "codex_resolve_project", "codex_threads", "codex_new",
            "codex_send", "codex_result",
        }
        assert result[2]["isError"] and content(result[2])["details"]["reason"] == "not_listening"
        assert content(result[3])["matched"]
        assert result[4]["isError"] and content(result[4])["code"] == "PROJECT_NOT_FOUND"
        for reply in result[5:7]:
            assert content(reply)["status"] == "done"
            assert content(reply)["response"] == "本轮回执"
            assert content(reply)["threadId"] == id_
        assert content(result[7])["response"] == ""
        assert result[8]["isError"] and content(result[8])["code"] == "PROJECT_NOT_FOUND"

        state["local-projects"]["duplicate"] = {"id": "duplicate", "name": "duplicate", "rootPaths": [str(project)]}
        state_file.write_text(json.dumps(state), encoding="utf-8")

        class NoMainWindow(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                payload = b'[{"type":"node","url":"file:///node"}]'
                self.send_response(200)
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *_):
                pass

        with http.server.HTTPServer(("127.0.0.1", 0), NoMainWindow) as endpoint:
            runner = threading.Thread(target=endpoint.serve_forever)
            runner.start()
            try:
                environment["CODEX_DEBUG_PORT"] = str(endpoint.server_port)
                no_window, duplicate = requests(
                    node, environment,
                    tool(10, "codex_desktop_status"),
                    tool(11, "codex_resolve_project", directory=str(project)),
                )
                assert no_window["isError"] and content(no_window)["code"] == "NO_TARGET"
                assert duplicate["isError"] and content(duplicate)["details"]["ambiguous"]
            finally:
                endpoint.shutdown()
                runner.join()

        # Modern desktop installations may hold projects and roots only in the app-server database.
        state_file.unlink()
        with sqlite3.connect(database) as db:
            db.executescript(
                """
                CREATE TABLE projects (id TEXT PRIMARY KEY, name TEXT NOT NULL);
                CREATE TABLE project_idempotency_keys (key TEXT PRIMARY KEY, project_id TEXT NOT NULL);
                CREATE TABLE project_roots (project_id TEXT NOT NULL, position INTEGER NOT NULL, path TEXT NOT NULL);
                CREATE TABLE threads (id TEXT PRIMARY KEY, cwd TEXT NOT NULL, project_id TEXT);
                """
            )
            db.execute("INSERT INTO projects VALUES ('app-project', '现代项目')")
            sidebar_id = str(uuid.uuid4())
            db.execute("INSERT INTO project_idempotency_keys VALUES (?, 'app-project')", (sidebar_id,))
            db.executemany("INSERT INTO project_roots VALUES (?, ?, ?)", [
                ("app-project", 0, str(project)), ("app-project", 1, str(other)),
            ])
            db.execute("INSERT INTO threads VALUES (?, ?, NULL)", (id_, str(project)))
            db.commit()
            before = database.read_bytes()
            current, secondary, recovered = requests(
                node, environment,
                tool(12, "codex_resolve_project", directory=str(project)),
                tool(13, "codex_resolve_project", directory=str(other)),
                tool(14, "codex_result", directory=str(project), threadId=id_, dispatchId=receipt),
            )
            assert content(current)["projectId"] == "app-project"
            assert content(current)["registry"] == "app-server"
            assert content(current)["sidebarIds"] == [sidebar_id]
            assert secondary["isError"] and content(secondary)["details"]["ambiguous"]
            assert content(recovered)["response"] == "本轮回执"
            assert database.read_bytes() == before

            db.execute("UPDATE threads SET project_id = 'another-project' WHERE id = ?", (id_,))
            db.execute("INSERT INTO projects VALUES ('duplicate-id', '同目录的另一个项目')")
            db.execute("INSERT INTO project_roots VALUES ('duplicate-id', 0, ?)", (str(project),))
            db.commit()
            ambiguous = requests(
                node, environment, tool(15, "codex_resolve_project", directory=str(project)),
            )[0]
            assert ambiguous["isError"] and content(ambiguous)["details"]["ambiguous"]

            db.execute("DELETE FROM project_roots WHERE project_id = 'duplicate-id'")
            db.commit()
            foreign = requests(
                node, environment,
                tool(16, "codex_result", directory=str(project), threadId=id_, dispatchId=receipt),
            )[0]
            assert foreign["isError"] and content(foreign)["code"] == "THREAD_NOT_FOUND"

    print("PASS: visible Codex desktop bridge, legacy and app-server project registries, scoped receipts and readiness")


if __name__ == "__main__":
    main()
