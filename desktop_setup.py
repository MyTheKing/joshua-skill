"""Register the two visible desktop bridges with the current user's clients."""

import json
from pathlib import Path
from tempfile import NamedTemporaryFile

FORWARD = "team_gemini_desktop"
REVERSE = "team_codex_desktop"
SIDECAR = "codex-conversation-bridge"
CLAUDE_MCP_TEMPLATE = Path(__file__).resolve().parent / "packages/claude/desktop-mcp.template.json"


def read_object(path):
    if path.is_symlink():
        raise ValueError(f"Configuration is a symbolic link: {path}")
    try:
        original = path.read_bytes()
    except FileNotFoundError:
        return None, {}
    data = json.loads(original)
    if not isinstance(data, dict):
        raise ValueError(f"Expected a JSON object in {path}.")
    return original, data


def object_at(data, key, path):
    value = data.setdefault(key, {})
    if not isinstance(value, dict):
        raise ValueError(f"Expected an object for {key} in {path}.")
    return value


def write_bytes(path, original, updated):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as file:
        staged = Path(file.name)
        try:
            file.write(updated)
            file.close()
            if path.is_symlink():
                raise ValueError(f"Configuration is a symbolic link: {path}")
            current = path.read_bytes() if path.exists() else None
            if current != original:
                raise ValueError(f"Configuration changed during installation: {path}")
            staged.replace(path)
        finally:
            staged.unlink(missing_ok=True)


def write_object(path, original, data):
    write_bytes(path, original, (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())


def sidecar_definition(bundle, python):
    return {
        "display_name": "Codex Conversation Bridge",
        "description": "Explicit local read and write requests for Antigravity conversations.",
        "command": python,
        "args": ["-B", str(bundle / "codex-to-gemini" / "bridge.py"), "serve"],
        "restart_policy": "always",
    }


def legacy_sidecar(definition, home):
    args = definition.get("args")
    command = definition.get("command")
    return (
        definition.get("display_name") == "Codex Conversation Bridge"
        and isinstance(command, str)
        and Path(command).is_absolute()
        and Path(command).is_file()
        and isinstance(args, list)
        and len(args) == 2
        and args[1] == "serve"
        and isinstance(args[0], str)
        and (Path(args[0]) == home / ".codex/skills/gemini-read-write/scripts/bridge.py"
             or Path(args[0]) == home / ".agents/skills/gemini-read-write/scripts/bridge.py")
        and Path(args[0]).is_file()
    )


def configure_sidecar(bundle, python, home, sync):
    config = home / ".gemini/config/config.json"
    definition = config.parent / "sidecars" / SIDECAR / "sidecar.json"
    expected = sidecar_definition(bundle, python)
    original_definition, data = read_object(definition)
    original, settings = read_object(config)
    sidecars = object_at(settings, "sidecars", config)
    entry = object_at(sidecars, SIDECAR, config)
    if original_definition is not None and data != expected and not legacy_sidecar(data, home):
        print(f"  conflict: Antigravity Sidecar definition {definition}")
        return False
    if "enabled" in entry and entry["enabled"] is not True:
        print(f"  conflict: Antigravity Sidecar {SIDECAR} is disabled")
        return False
    if sync and original_definition is None:
        write_object(definition, None, expected)
        original_definition = definition.read_bytes()
    if sync and entry.get("enabled") is not True:
        entry["enabled"] = True
        write_object(config, original, settings)
    ready = original_definition is not None and entry.get("enabled") is True
    print(f"  {'current' if ready else 'missing'}: Antigravity Sidecar {SIDECAR}")
    return ready


def claude_mcp_entry(name, bundle, **paths):
    template = json.loads(CLAUDE_MCP_TEMPLATE.read_text(encoding="utf-8"))["mcpServers"][name]
    paths["desktop_bundle"] = str(bundle)
    entry = {
        "type": template["type"],
        "command": template["command"].format_map(paths),
        "args": [argument.format_map(paths) for argument in template["args"]],
    }
    if "env" in template:
        entry["env"] = {key: value.format_map(paths) for key, value in template["env"].items()}
    return entry


def configure_reverse(bundle, node, config, codex_home, sync, *, client):
    codex_home = str(codex_home.resolve())
    if client == "Claude":
        expected = claude_mcp_entry(REVERSE, bundle, node=node, codex_home=codex_home)
        reverse_env = expected.pop("env")
    else:
        expected = {"command": node, "args": [str(bundle / "gemini-to-codex" / "server.mjs")]}
        reverse_env = {"CODEX_HOME": codex_home}
    original, data = read_object(config)
    servers = object_at(data, "mcpServers", config)
    if REVERSE in servers:
        entry = servers[REVERSE]
        if not isinstance(entry, dict) or entry.get("disabled") is True or any(
            entry.get(key) != value for key, value in expected.items()
        ):
            print(f"  conflict: {client} MCP {REVERSE}")
            return False
        entry_env = object_at(entry, "env", config)
        if "CODEX_HOME" in entry_env and entry_env["CODEX_HOME"] != reverse_env["CODEX_HOME"]:
            print(f"  conflict: {client} MCP {REVERSE} CODEX_HOME")
            return False
        if "CODEX_HOME" not in entry_env:
            if not sync:
                print(f"  missing: {client} MCP {REVERSE} CODEX_HOME")
                return False
            entry_env.update(reverse_env)
            write_object(config, original, data)
    elif sync:
        servers[REVERSE] = {**expected, "env": reverse_env}
        write_object(config, original, data)
    ready = REVERSE in servers
    print(f"  {'current' if ready else 'missing'}: {client} MCP {REVERSE}")
    return ready


def codex_mcp_entry(codex, codex_home, client_command):
    if not codex_home.is_dir():
        return None
    servers = json.loads(client_command(codex, "mcp", "list", "--json"))
    if not isinstance(servers, list) or any(not isinstance(server, dict) for server in servers):
        raise ValueError("Unexpected result from codex mcp list.")
    return next((server for server in servers if server.get("name") == FORWARD), None)


def configure_forward(bundle, python, codex, codex_home, sync, client_command):
    command = [python, "-B", str(bundle / "codex-to-gemini" / "server.py")]
    entry = codex_mcp_entry(codex, codex_home, client_command)
    if entry is None and sync:
        client_command(codex, "mcp", "add", FORWARD, "--", *command)
        entry = codex_mcp_entry(codex, codex_home, client_command)
    transport = entry.get("transport", {}) if entry is not None else {}
    ready = (
        entry is not None and entry.get("enabled", True)
        and isinstance(transport, dict)
        and transport.get("command") == command[0] and transport.get("args") == command[1:]
    )
    print(f"  {'current' if ready else 'missing' if entry is None else 'conflict'}: Codex MCP {FORWARD}")
    return ready


def configure_claude_forward(bundle, python, config, sync):
    original, data = read_object(config)
    servers = object_at(data, "mcpServers", config)
    expected = claude_mcp_entry(FORWARD, bundle, python=python)
    if FORWARD not in servers and sync:
        servers[FORWARD] = expected
        write_object(config, original, data)
    entry = servers.get(FORWARD)
    ready = isinstance(entry, dict) and not entry.get("disabled") and all(
        entry.get(key) == value for key, value in expected.items()
    )
    state = "current" if ready else "conflict" if FORWARD in servers else "missing"
    print(f"  {state}: Claude MCP {FORWARD}")
    return ready
