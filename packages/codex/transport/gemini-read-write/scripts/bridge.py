#!/usr/bin/env python3
"""Use the desktop Antigravity conversation API from a local shell."""

import argparse
from contextlib import contextmanager
import http.client
import json
import os
from pathlib import Path
import socket
import socketserver
import stat
import subprocess
import tempfile
import sys
from urllib.parse import unquote, urlsplit
from uuid import NAMESPACE_URL, UUID, uuid5


SIDECAR = "codex-conversation-bridge"
CONFIG = Path.home() / ".gemini" / "config"
SOCKET = Path.home() / ".gemini" / "antigravity" / "sidecar_data" / SIDECAR / "data" / "bridge.sock"
MAX_REQUEST = 131072
LEGACY_TASK_PREFIX = "origin=codex; role=gemini-helper; hop=1; task_id="
LEGACY_TASK_RULE = (
    "本轮由 Codex 主控。仅完成下文明确的任务，默认只读；仅可写明确授权的产物路径。在当前会话直接回报。"
    "禁止调用 Codex、反向桥接或任何其他代理，禁止安装依赖、修改全局配置、提交、发布或执行未授权外部操作。"
)


def call(method, payload, service="product.v1.ConversationService"):
    address = os.environ.get("ANTIGRAVITY_LS_ADDRESS")
    token = os.environ.get("ANTIGRAVITY_CSRF_TOKEN")
    if not address or not token:
        raise ValueError("Antigravity has not provided the Sidecar service context")
    connection = http.client.HTTPConnection(address, timeout=10)
    try:
        connection.request(
            "POST",
            f"/{service}/{method}",
            body=json.dumps(payload),
            headers={
                "Content-Type": "application/json",
                "Connect-Protocol-Version": "1",
                "x-antigravity-csrf-token": token,
            },
        )
        response = connection.getresponse()
        result = json.load(response)
        if response.status != 200:
            raise ValueError(result.get("message") or f"ConversationService HTTP {response.status}")
        return result
    finally:
        connection.close()


def get_conversation(conversation_id):
    result = call("GetConversation", {"conversationId": conversation_id})
    return result.get("conversation", result)


def resolve_workdir(workdir):
    directory = Path(workdir)
    if not directory.is_absolute() or not directory.is_dir():
        raise ValueError("The sending directory must be an existing absolute directory")
    return directory.resolve()


def project_folders(project):
    folders = set()
    resources = project.get("projectResources") or {}
    for resource in resources.get("resources", []):
        uri = urlsplit(resource.get("folderUri") or resource.get("gitFolder", {}).get("folderUri", ""))
        if uri.scheme != "file" or uri.netloc not in {"", "localhost"}:
            raise ValueError("Project contains a resource whose local folder cannot be verified")
        path = Path(unquote(uri.path))
        if not path.is_absolute():
            raise ValueError("Configured project folder is not an absolute path")
        folders.add(path.resolve())
    return folders


def project_for_directory(workdir, *, allow_unregistered=False):
    directory = resolve_workdir(workdir)

    projects = set()
    for path in (CONFIG / "projects").glob("*.json"):
        project = json.loads(path.read_text(encoding="utf-8"))
        try:
            folders = project_folders(project)
        except ValueError:
            continue
        if directory in folders:
            if folders != {directory}:
                raise ValueError("The directory belongs to a multi-folder Antigravity project")
            projects.add(str(UUID(project["id"])))

    if not projects and allow_unregistered:
        return None
    if len(projects) != 1:
        raise ValueError(
            f"Expected one Antigravity project for {directory}, found {len(projects)}. "
            "Open the same local folder in Antigravity and verify the project before retrying."
        )
    return projects.pop()


def register_directory(workdir, name):
    directory = resolve_workdir(workdir)
    project_id = project_for_directory(directory, allow_unregistered=True)
    service = "exa.language_server_pb.LanguageServerService"
    if not project_id:
        uri = directory.as_uri()
        project_id = str(uuid5(NAMESPACE_URL, f"antigravity-local-project:{uri}"))
        call("CreateProject", {
            "backend": "BACKEND_TYPE_LOCAL",
            "project": {
                "id": project_id,
                "name": name or directory.name,
                "projectResources": {"resources": [{"folderUri": uri}]},
            },
        }, service)
    project = call("ReadProject", {"id": project_id}, service)["project"]
    if project.get("id") != project_id or project_folders(project) != {directory}:
        raise ValueError("Antigravity did not confirm the registered directory")
    return {"project_id": project_id, "directory": str(directory), "name": project.get("name")}


def send_message(conversation_id, message, project_id):
    conversation = get_conversation(conversation_id)
    if conversation.get("id") != conversation_id:
        raise ValueError("Antigravity returned a different conversation ID")
    metadata = conversation.get("metadata", {})
    if metadata.get("projectId") != project_id:
        raise ValueError("The target conversation belongs to a different directory's project")
    if metadata.get("environmentId"):
        raise ValueError("The target uses an explicit environment whose directory has not been verified")
    state = conversation.get("state", {}).get("runState")
    if state != "RUN_STATE_IDLE":
        raise ValueError(f"Conversation is not idle ({state or 'unknown'})")

    executable = os.environ.get("ANTIGRAVITY_AGENTAPI_EXE")
    command = [executable, "agentapi"] if executable else ["agentapi"]
    result = subprocess.run(
        [*command, "send-message", "--", conversation_id, message],
        capture_output=True, text=True, timeout=25, check=False,
    )
    if result.returncode:
        raise ValueError(result.stdout.strip() or result.stderr.strip() or "agentapi send-message failed")
    return {"conversation_id": conversation_id, "accepted": True, "receipt": json.loads(result.stdout)}


def handle(request):
    operation = request["operation"]
    if operation == "register":
        return register_directory(request["workdir"], request.get("name"))
    if operation in {"send", "new"}:
        project_id = project_for_directory(request["workdir"])
    if operation == "list":
        options = {"pageSize": 50, "includeArchived": bool(request.get("include_archived"))}
        if request.get("project_id"):
            options["projectId"] = str(UUID(request["project_id"]))
        if request.get("page_token"):
            options["pageToken"] = request["page_token"]
        return call("ListConversations", options)
    if operation == "new":
        if request.get("project_id") and str(UUID(request["project_id"])) != project_id:
            raise ValueError("The requested project does not match the sending directory")
        options = {"projectId": project_id}
        for key in ("title", "model"):
            if request.get(key):
                options[key] = request[key]
        if request.get("message"):
            options["prompt"] = [{"text": request["message"]}]
        return call("CreateConversation", options)

    conversation_id = str(UUID(request["conversation_id"]))
    if operation == "status":
        return get_conversation(conversation_id)
    if operation == "send":
        message = request["message"]
        if not isinstance(message, str) or not message.strip() or "\0" in message:
            raise ValueError("Message must be nonempty text without NUL characters")
        return send_message(conversation_id, message, project_id)
    raise ValueError("Unknown conversation operation")


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(5)
        try:
            line = self.rfile.readline(MAX_REQUEST + 1)
            if len(line) > MAX_REQUEST:
                raise ValueError("Request exceeds the local message size limit")
            result = {"ok": True, "result": handle(json.loads(line))}
        except (ValueError, TypeError, AttributeError, KeyError, OSError, http.client.HTTPException,
                subprocess.TimeoutExpired) as error:
            result = {"ok": False, "error": str(error)}
        try:
            self.wfile.write(json.dumps(result, ensure_ascii=False).encode("utf-8") + b"\n")
        except (BrokenPipeError, ConnectionResetError):
            pass


@contextmanager
def socket_directory():
    # A relative socket address fits sockaddr_un even when the home path does not.
    directory = os.open(SOCKET.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if os.fstat(directory).st_uid != os.getuid():
            raise ValueError("Antigravity Sidecar socket directory belongs to another account.")
        original = os.open(".", os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fchdir(directory)
            yield Path(SOCKET.name)
        finally:
            try:
                os.fchdir(original)
            finally:
                os.close(original)
    finally:
        os.close(directory)


def serve():
    SOCKET.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with socket_directory() as path:
        if path.exists() or path.is_symlink():
            socket_info = path.lstat()
            if not stat.S_ISSOCK(socket_info.st_mode) or socket_info.st_uid != os.getuid():
                raise ValueError("Sidecar socket path is already occupied")
            with socket.socket(socket.AF_UNIX) as probe:
                probe.settimeout(1)
                try:
                    probe.connect(str(path))
                except ConnectionRefusedError:
                    current = path.lstat()
                    if (current.st_dev, current.st_ino) != (socket_info.st_dev, socket_info.st_ino):
                        return
                    path.unlink()
                else:
                    return
        previous_mask = os.umask(0o177)
        try:
            server = socketserver.UnixStreamServer(str(path), Handler)
        finally:
            os.umask(previous_mask)
    with server:
        server.serve_forever()


def connect():
    client = socket.socket(socket.AF_UNIX)
    client.settimeout(40)
    try:
        with socket_directory() as path:
            socket_info = path.lstat()
            if (not stat.S_ISSOCK(socket_info.st_mode) or socket_info.st_uid != os.getuid()
                    or socket_info.st_mode & 0o077):
                raise ValueError("Antigravity Sidecar socket is not private to the current account.")
            client.connect(str(path))
        return client
    except (FileNotFoundError, ConnectionRefusedError) as error:
        client.close()
        raise ValueError(
            "Antigravity Sidecar is not listening. Open Antigravity and check the installed Sidecar."
        ) from error
    except BaseException:
        client.close()
        raise


def install():
    sidecar = CONFIG / "sidecars" / SIDECAR / "sidecar.json"
    definition = {
        "display_name": "Codex Conversation Bridge",
        "description": "Explicit local read and write requests for Antigravity conversations.",
        "command": sys.executable,
        "args": [str(Path(__file__).resolve()), "serve"],
        "restart_policy": "always",
    }
    sidecar.parent.mkdir(parents=True, exist_ok=True)
    if sidecar.exists():
        if json.loads(sidecar.read_text()) != definition:
            raise ValueError(f"Existing Sidecar definition conflicts at {sidecar}")
    else:
        sidecar.write_text(json.dumps(definition, indent=2) + "\n")

    config = CONFIG / "config.json"
    original = config.read_bytes()
    data = json.loads(original)
    entry = data.setdefault("sidecars", {}).setdefault(SIDECAR, {})
    if entry.get("enabled") is True:
        return
    entry["enabled"] = True
    with tempfile.NamedTemporaryFile(mode="w", dir=config.parent, delete=False) as temporary:
        path = Path(temporary.name)
        json.dump(data, temporary, ensure_ascii=False, indent=2)
        temporary.write("\n")
    try:
        if config.read_bytes() != original:
            raise ValueError("Antigravity configuration changed during installation. Retry installation.")
        path.replace(config)
    finally:
        path.unlink(missing_ok=True)


def refresh_legacy_task(message):
    header, separator, body = message.partition("\n")
    rule, blank_line, brief = body.partition("\n\n")
    if not separator or not blank_line or rule != LEGACY_TASK_RULE or not header.startswith(LEGACY_TASK_PREFIX):
        return message
    try:
        UUID(header.removeprefix(LEGACY_TASK_PREFIX))
    except ValueError:
        return message
    # A running older MCP process still needs its original marker to collect this result.
    return f"{header}\n{brief}"


def request(operation, args):
    payload = vars(args) | {"operation": operation}
    if operation in {"send", "new", "register"}:
        payload["workdir"] = str(Path.cwd().resolve())
    if operation in {"send", "new"}:
        payload["message"] = sys.stdin.read() if operation == "send" or args.with_message else None
    if operation == "new" and payload["message"]:
        payload["message"] = refresh_legacy_task(payload["message"])
    with connect() as client:
        client.sendall(json.dumps(payload).encode("utf-8") + b"\n")
        with client.makefile("rb") as stream:
            return json.load(stream)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    commands.add_parser("install")
    commands.add_parser("check")
    commands.add_parser("serve")
    listing = commands.add_parser("list")
    listing.add_argument("--project-id")
    listing.add_argument("--page-token")
    listing.add_argument("--include-archived", action="store_true")
    commands.add_parser("register").add_argument("--name")
    for name in ("status", "send"):
        commands.add_parser(name).add_argument("conversation_id")
    new = commands.add_parser("new")
    new.add_argument("--project-id")
    new.add_argument("--title")
    new.add_argument("--model")
    new.add_argument("--with-message", action="store_true")
    args = parser.parse_args()
    try:
        if args.operation == "serve":
            serve()
        elif args.operation == "install":
            install()
            print("Antigravity Sidecar enabled")
        elif args.operation == "check":
            with connect():
                print(json.dumps({"ok": True, "result": {"listening": True}}))
        else:
            result = request(args.operation, args)
            print(json.dumps(result, ensure_ascii=False))
            if not result["ok"]:
                return 1
    except (OSError, ValueError, http.client.HTTPException, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
