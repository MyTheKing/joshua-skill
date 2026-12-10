"""Exercise cmux task placement, isolation and receipt parsing without opening a window."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from cmux import manager


IDS = {key: str(uuid4()) for key in manager.COORDINATES}
CHILD = IDS | {"surface_id": str(uuid4())}
OTHER = str(uuid4())


def run_test(directory):
    project = directory / "team repo"
    project.mkdir()
    order = [IDS["surface_id"], OTHER]
    screens = {}
    child = CHILD
    wrong_workspace = False
    launches = []

    def fake_cmux(command, *arguments, as_json=True):
        if command == "identify":
            return {"caller": IDS}
        if command == "new-surface":
            launch = arguments[arguments.index("--command") + 1]
            launches.append(launch)
            assert "private task prompt" not in launch
            assert arguments[arguments.index("--working-directory") + 1] == str(project)
            order.append(child["surface_id"])
            return child | ({"workspace_id": str(uuid4())} if wrong_workspace else {})
        if command == "list-pane-surfaces":
            assert arguments[arguments.index("--pane") + 1] == IDS["pane_id"]
            return {"surfaces": [{"id": value} for value in order]}
        if command == "reorder-surface":
            source_id = arguments[arguments.index("--after") + 1]
            child_id = arguments[arguments.index("--surface") + 1]
            order.remove(child_id)
            order.insert(order.index(source_id) + 1, child_id)
            return ""
        if command == "read-screen":
            limit = int(arguments[arguments.index("--lines") + 1])
            screen = screens[arguments[arguments.index("--surface") + 1]]
            return {"text": "\n".join(screen.splitlines()[-limit:])}
        raise AssertionError((command, arguments))

    environment = {
        "CMUX_WORKSPACE_ID": IDS["workspace_id"],
        "CMUX_SURFACE_ID": IDS["surface_id"],
        manager.DIRECTORY_ENV: str(project),
    }
    with (
        patch.dict(manager.os.environ, environment, clear=True),
        patch.object(manager.Path, "home", return_value=directory),
        patch.object(manager, "cmux", side_effect=fake_cmux),
        patch.object(manager, "executable", return_value="/usr/bin/true"),
    ):
        source = manager.caller_context()
        assert source == IDS
        profile = str(directory / "codex profile")
        with patch.object(manager.os, "isatty", return_value=True):
            command, env = manager.interactive_command(
                "codex", [], source, cwd=project, read_only=True, codex_home=profile,
            )
        config = {command[index + 1] for index, flag in enumerate(command) if flag == "-c"}
        assert f'mcp_servers.team_cmux.command="{sys.executable}"' in config
        assert f'mcp_servers.team_cmux.args=["{Path(manager.__file__).resolve()}", "mcp"]' in config
        assert f'mcp_servers.team_cmux.env.CMUX_SURFACE_ID="{IDS["surface_id"]}"' in config
        assert f'mcp_servers.team_cmux.env.CODEX_HOME="{profile}"' in config and env["CODEX_HOME"] == profile
        assert env[manager.READ_ONLY_ENV] == "1"
        assert command[command.index("--ask-for-approval") + 1] == "never"
        claude_profile = str(directory / "claude profile")
        with patch.object(manager.os, "isatty", return_value=True):
            command, env = manager.interactive_command(
                "claude", [], source, cwd=project, read_only=True, prompt="--looks-like-an-option",
                claude_config_dir=claude_profile,
            )
        entry = json.loads(command[command.index("--mcp-config") + 1])["mcpServers"][manager.NAME]
        assert entry["alwaysLoad"] is True
        assert entry["env"]["CMUX_SURFACE_ID"] == IDS["surface_id"]
        assert entry["env"][manager.READ_ONLY_ENV] == "1" and entry["env"]["CLAUDE_CONFIG_DIR"] == claude_profile
        assert env["CLAUDE_CONFIG_DIR"] == claude_profile
        assert command[command.index("--tools") + 1] == "Read,Glob,Grep" and "--strict-mcp-config" in command
        assert command[-2:] == ["--", "--looks-like-an-option"]
        result = manager.dispatch("agy", str(project), "Independent check", "private task prompt", True)
        assert result["state"] == "running" and result["placement_verified"]
        assert order[1] == CHILD["surface_id"]
        task_id = result["id"]
        request = manager.read_json(manager.jobs() / task_id / "request.json")
        screens[CHILD["surface_id"]] = manager.prompt_for(request)
        assert manager.read_task(task_id)["state"] == "running"

        with patch.object(manager, "caller_context", return_value=CHILD):
            try:
                manager.dispatch("codex", str(project), "Nested", "Attempted write", False)
            except ValueError as error:
                assert "read-only worker" in str(error)
            else:
                raise AssertionError("Read-only task could dispatch a write worker")
            try:
                manager.read_task(task_id)
            except ValueError as error:
                assert "original" in str(error)
            else:
                raise AssertionError("A different surface could read the receipt")

        tag = task_id.replace("-", "")[:12]
        screens[CHILD["surface_id"]] += f"\n• TM-REPLY-{tag}\nVerified the visible worker.\n  TM-END-{tag}"
        final = manager.read_task(task_id)
        assert final["state"] == "done"
        assert final["reply"] == "Verified the visible worker."
        assert manager.list_sessions()[0]["state"] == "done"
        with patch.dict(manager.os.environ, {manager.DIRECTORY_ENV: str(directory)}):
            assert manager.list_sessions() == []
            try:
                manager.read_task(task_id)
            except ValueError as error:
                assert "original" in str(error)
            else:
                raise AssertionError("The source surface exposed a receipt to another project")

        second = IDS | {"surface_id": str(uuid4())}
        child = second
        with patch.dict(manager.os.environ, {"CLAUDE_CONFIG_DIR": claude_profile}):
            another = manager.dispatch("claude", str(project), "Second check", "private task prompt", True)
        assert another["placement_verified"] and another["id"] != task_id and order[1] == second["surface_id"]
        request = manager.read_json(manager.jobs() / another["id"] / "request.json")
        assert request["claude_config_dir"] == claude_profile
        screens[second["surface_id"]] = "Quick safety check\nYes, I trust this folder"
        assert manager.read_task(another["id"])["state"] == "awaiting_input"
        tag = another["id"].replace("-", "")[:12]
        long_reply = "\n".join(f"Result line {number}" for number in range(280))
        screens[second["surface_id"]] = f"⏺ TM-REPLY-{tag}\n{long_reply}\nTM-END-{tag}"
        recovered = manager.read_task(another["id"])
        assert recovered["state"] == "done" and recovered["reply"] == long_reply
        assert manager.read_task(task_id)["reply"] == "Verified the visible worker."

        child = IDS | {"surface_id": str(uuid4())}
        with patch.object(manager, "caller_context", return_value=second):
            nested = manager.dispatch("codex", str(project), "Nested check", "private task prompt", True)
            assert {row["id"] for row in manager.list_sessions()} == {nested["id"]}
        assert {row["id"] for row in manager.list_sessions()} == {task_id, another["id"]}
        try:
            manager.read_task(nested["id"])
        except ValueError as error:
            assert "original" in str(error)
        else:
            raise AssertionError("A parent reached into its child's receipt inbox")

        child = IDS | {"surface_id": str(uuid4())}
        wrong_workspace = True
        failed = manager.dispatch("codex", str(project), "Outside pane", "private task prompt", True)
        assert failed["state"] == "failed" and not failed["placement_verified"]
        assert not (manager.jobs() / failed["id"] / "request.json").exists()
        assert len(launches) == 4

    init = manager.handle_message(b'{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}')
    assert init["result"]["serverInfo"]["name"] == "team_cmux"


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        run_test(Path(directory).resolve())
    print("PASS: cmux placement, caller isolation, read-only inheritance, and completion")
