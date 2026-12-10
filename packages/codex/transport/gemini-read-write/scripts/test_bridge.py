import json
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
from unittest.mock import patch

from bridge import handle, project_for_directory


conversation_id = "01234567-0123-4567-8123-456789abcdef"
project_id = "11111111-2222-4333-8444-555555555555"
other_project = "77777777-2222-4333-8444-555555555555"
prompt = "第一行\n测试回复1"
receipt = {"response": {"sendMessage": {"recipientId": conversation_id, "content": prompt}}}


def expect_rejected(request, error_text):
    try:
        handle(request)
    except ValueError as error:
        assert error_text in str(error)
    else:
        raise AssertionError("Scoped conversation write was accepted unexpectedly")


with TemporaryDirectory() as temporary:
    root = Path(temporary).resolve()
    projects = root / "projects"
    projects.mkdir()
    workspace = root / "项目目录"
    workspace.mkdir()
    other_workspace = root / "其他目录"
    other_workspace.mkdir()
    isolated = root / "独立目录"
    isolated.mkdir()
    shortcut = root / "shortcut"
    shortcut.symlink_to(workspace, target_is_directory=True)
    send = {
        "operation": "send", "conversation_id": conversation_id,
        "message": prompt, "workdir": str(workspace),
    }

    def save_project(identifier, directory, *, git=True):
        folder = {"folderUri": directory.as_uri()}
        (projects / f"{identifier}.json").write_text(json.dumps({
            "id": identifier,
            "projectResources": {"resources": [{"gitFolder": folder} if git else folder]},
        }))

    save_project(project_id, workspace)
    save_project(other_project, other_workspace, git=False)

    with patch("bridge.CONFIG", root), patch("bridge.call") as rpc, patch("bridge.subprocess.run") as run:
        assert project_for_directory(str(shortcut)) == project_id
        assert project_for_directory(str(other_workspace)) == other_project
        expect_rejected({**send, "workdir": str(root)}, "found 0")
        rpc.assert_not_called()
        run.assert_not_called()

        rpc.return_value = {"conversation": {
            "id": conversation_id, "metadata": {"projectId": other_project},
            "state": {"runState": "RUN_STATE_IDLE"},
        }}
        expect_rejected(send, "different directory")
        run.assert_not_called()

        rpc.return_value["conversation"]["metadata"]["projectId"] = project_id
        rpc.return_value["conversation"]["metadata"]["environmentId"] = "different-worktree"
        expect_rejected(send, "explicit environment")
        run.assert_not_called()
        del rpc.return_value["conversation"]["metadata"]["environmentId"]
        rpc.return_value["conversation"]["state"]["runState"] = "RUN_STATE_RUNNING"
        expect_rejected(send, "not idle")
        run.assert_not_called()

        rpc.return_value["conversation"]["state"]["runState"] = "RUN_STATE_IDLE"
        run.return_value = CompletedProcess([], 0, json.dumps(receipt), "")
        assert handle(send)["receipt"] == receipt
        assert run.call_args.args[0][-4:] == ["send-message", "--", conversation_id, prompt]
        rpc.assert_called_with("GetConversation", {"conversationId": conversation_id})

        new = {**send, "operation": "new", "project_id": project_id}
        expect_rejected({**new, "project_id": other_project}, "does not match")
        handle(new)
        rpc.assert_called_with("CreateConversation", {
            "projectId": project_id, "prompt": [{"text": prompt}],
        })

        def project_rpc(method, payload, service):
            assert service == "exa.language_server_pb.LanguageServerService"
            if method == "CreateProject":
                assert payload["backend"] == "BACKEND_TYPE_LOCAL"
                assert payload["project"]["projectResources"] == {
                    "resources": [{"folderUri": isolated.as_uri()}],
                }
                save_project(payload["project"]["id"], isolated, git=False)
                return {}
            assert method == "ReadProject"
            return {"project": json.loads((projects / f'{payload["id"]}.json').read_text())}

        rpc.side_effect = project_rpc
        register = {"operation": "register", "workdir": str(isolated), "name": "独立项目"}
        registered = handle(register)
        assert project_for_directory(str(isolated)) == registered["project_id"]
        rpc.reset_mock()
        assert handle(register)["project_id"] == registered["project_id"]
        rpc.assert_called_once()

        save_project(other_project, workspace)
        expect_rejected(send, "found 2")
