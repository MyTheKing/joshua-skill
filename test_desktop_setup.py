"""Exercise desktop installation from a fresh clone in a separate user profile."""

import json
import os
from pathlib import Path
import plistlib
import shlex
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

import sync


REPO = Path(__file__).resolve().parent
FORWARD = "team_gemini_desktop"
REVERSE = "team_codex_desktop"
SIDECAR = "codex-conversation-bridge"


FAKE_CODEX = r'''
import json
import os
from pathlib import Path
import sys

path = Path(os.environ["CODEX_HOME"]) / "test-mcp.json"
servers = json.loads(path.read_text()) if path.exists() else []
arguments = sys.argv[1:]
if arguments == ["mcp", "list", "--json"]:
    print(json.dumps(servers))
elif arguments[:2] == ["mcp", "add"] and arguments[3] == "--":
    _, _, name, _, command, *args = arguments
    assert all(server["name"] != name for server in servers), arguments
    path.parent.mkdir(parents=True, exist_ok=True)
    servers.append({"name": name, "enabled": True,
                    "transport": {"type": "stdio", "command": command, "args": args}})
    path.write_text(json.dumps(servers))
else:
    raise SystemExit(f"Unexpected Codex invocation: {arguments!r}")
'''


def run(directory, *command, env=None, code=0):
    result = subprocess.run(command, cwd=directory, env=env, capture_output=True, text=True, timeout=60)
    assert result.returncode == code, (command, result.stdout, result.stderr)
    return result.stdout + result.stderr


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def executable(path, script):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n" + script, encoding="utf-8")
    path.chmod(0o755)


def create_application(home, filename, bundle_id):
    app = home / "Applications" / filename
    plist = app / "Contents/Info.plist"
    plist.parent.mkdir(parents=True)
    plist.write_bytes(plistlib.dumps({"CFBundleIdentifier": bundle_id}))
    return app


def snapshot(root):
    return {
        path.relative_to(root): (path.stat().st_mtime_ns, path.read_bytes())
        for path in root.rglob("*") if path.is_file() and path.name != "collaboration.json"
    }


def exercise_install(work):
    upstream = work / "upstream"
    checkout = work / "clone with spaces"
    shutil.copytree(
        REPO, upstream,
        ignore=shutil.ignore_patterns(".git", "__pycache__", "oil-frontend", "screenwriting-master"),
    )
    run(upstream, "git", "init", "-b", "main")
    run(upstream, "git", "config", "user.name", "Desktop Install Test")
    run(upstream, "git", "config", "user.email", "test@example.invalid")
    run(upstream, "git", "add", ".")
    run(upstream, "git", "commit", "-m", "Initial release")
    run(work, "git", "clone", str(upstream), str(checkout))

    home = work / "fresh user profile"
    codex_home = home / "custom Codex home"
    binaries = work / "fixture bin"
    codex_app = create_application(home, "ChatGPT.app", "com.openai.codex")
    agy_app = create_application(home, "Antigravity.app", "com.google.antigravity")
    executable(binaries / "node", 'test "$1" = --version || exit 2\nprintf "%s\\n" "$TEAM_TEST_NODE_VERSION"\n')
    executable(binaries / "claude", "exit 0\n")
    (binaries / "git").symlink_to(shutil.which("git"))
    codex_fixture = work / "fake codex mcp.py"
    codex_fixture.write_text(FAKE_CODEX, encoding="utf-8")
    codex_cli = codex_app / "Contents/Resources/codex-cli/bin/codex"
    executable(codex_cli, f'exec {shlex.quote(sys.executable)} -B {shlex.quote(str(codex_fixture))} "$@"\n')
    env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), CODEX_HOME=str(codex_home),
               PATH=os.pathsep.join((str(binaries), "/usr/bin", "/bin")), TEAM_TEST_NODE_VERSION="v22.0.0")
    env.pop("CLAUDE_CONFIG_DIR", None)

    def client(*args, code=0, override=None):
        if args[0] in ("sync", "update") and "--harness" not in args:
            args += ("--harness", "codex-desktop", "--harness", "antigravity-desktop",
                     "--harness", "claude-cli", "--collaboration", "enabled")
        return run(checkout, sys.executable, "sync.py", *args, code=code, env=env if override is None else override)

    with patch.dict(os.environ, env, clear=True):
        apps = {"codex": codex_app, "antigravity": agy_app}
        assert "desktop" in sync.automatic_targets(apps, {"codex": None, "agy": None, "cmux": None})
        assert {"cmux", "desktop"} <= set(sync.automatic_targets(
            apps, {"codex": str(codex_cli), "agy": "agy", "cmux": "cmux"},
        ))

    agy_root = home / ".gemini/config"
    agy_config = agy_root / "config.json"
    agy_mcp = agy_root / "mcp_config.json"
    codex_mcp = codex_home / "test-mcp.json"
    claude_mcp = home / ".claude.json"
    sidecar = agy_root / "sidecars" / SIDECAR / "sidecar.json"
    codex_rules = codex_home / "AGENTS.override.md"
    dormant_codex_rules = codex_home / "AGENTS.md"
    agy_team_rule = agy_root / "rules/team-workflow.md"
    agy_personal_rule = agy_root / "rules/personal.md"
    unrelated = {"command": "/unrelated", "args": ["keep-me"]}
    unrelated_codex = {"name": "personal", "enabled": False, "transport": unrelated}
    write_json(agy_config, {"theme": "existing-test-theme", "sidecars": {"personal": {"enabled": False}}})
    write_json(agy_mcp, {"mcpServers": {"personal": unrelated}})
    write_json(codex_mcp, [unrelated_codex])
    write_json(claude_mcp, {"mcpServers": {"personal": unrelated}})
    codex_rules.write_bytes(b"# My active Codex instructions\n")
    dormant_codex_rules.write_bytes(b"# My fallback Codex instructions\n")
    agy_personal_rule.parent.mkdir(parents=True)
    agy_personal_rule.write_bytes(b"# My Antigravity rule\n")

    before = snapshot(home)
    detected = client("detect")
    assert "desktop" in detected and "Codex 应用" in detected and "Antigravity 应用" in detected
    old_node = {**env, "TEAM_TEST_NODE_VERSION": "v20.19.0"}
    old_detection = client("detect", override=old_node)
    assert "desktop" not in next(line for line in old_detection.splitlines() if line.startswith("检测到的安装组件"))
    client("status", "--target", "desktop", code=1)
    assert snapshot(home) == before

    bundled_node = codex_app / "Contents/Resources/cua_node/bin/node"
    executable(bundled_node, 'test "$1" = --version || exit 2\nprintf "v22.0.0\\n"\n')
    bundled_detection = client("detect", override=old_node)
    assert "desktop" in next(line for line in bundled_detection.splitlines() if line.startswith("检测到的安装组件"))
    bundled_node.unlink()

    client("sync", "--target", "auto")
    installed = home / ".local/share/codex-gemini-config/desktop"
    forward = installed / "codex-to-gemini/server.py"
    reverse = installed / "gemini-to-codex/server.mjs"
    assert forward.read_bytes() == (checkout / "desktop/bundle/codex-to-gemini/server.py").read_bytes()
    assert reverse.read_bytes() == (checkout / "desktop/bundle/gemini-to-codex/server.mjs").read_bytes()
    for skill_root in (codex_home / "skills", agy_root / "skills"):
        assert (skill_root / "team-workflow/SKILL.md").is_file()
    codex_servers = {entry["name"]: entry for entry in read_json(codex_mcp)}
    agy_servers = read_json(agy_mcp)["mcpServers"]
    assert str(forward) in codex_servers[FORWARD]["transport"]["args"]
    assert str(reverse) in agy_servers[REVERSE]["args"]
    assert agy_servers[REVERSE]["env"]["CODEX_HOME"] == str(codex_home.resolve())
    claude_servers = read_json(claude_mcp)["mcpServers"]
    assert claude_servers == {
        "personal": unrelated,
        REVERSE: {**agy_servers[REVERSE], "type": "stdio"},
        FORWARD: {"type": "stdio", "command": str(Path(sys.executable).absolute()), "args": ["-B", str(forward)]},
    }
    assert not (installed.parent / "cmux").exists()
    assert codex_servers["personal"] == unrelated_codex and agy_servers["personal"] == unrelated
    assert read_json(agy_config)["theme"] == "existing-test-theme"
    assert read_json(agy_config)["sidecars"]["personal"] == {"enabled": False}
    assert read_json(agy_config)["sidecars"][SIDECAR]["enabled"] is True
    assert str(installed / "codex-to-gemini/bridge.py") in read_json(sidecar)["args"]
    active = codex_rules.read_bytes()
    assert active.startswith(b"# My active Codex instructions\n")
    assert active.count(sync.RULE_BEGIN.encode()) == active.count(sync.RULE_END.encode()) == 1
    assert dormant_codex_rules.read_bytes() == b"# My fallback Codex instructions\n"
    assert agy_team_rule.read_bytes().startswith(b"---\ntrigger: always_on\n")
    assert agy_personal_rule.read_bytes() == b"# My Antigravity rule\n"

    before = snapshot(home)
    client("status", "--target", "desktop")
    client("sync", "--target", "desktop")
    assert snapshot(home) == before
    client("sync", "--target", "auto", "--harness", "codex-desktop", "--harness", "antigravity-desktop",
           "--harness", "claude-cli", "--collaboration", "disabled")
    assert snapshot(home) == before

    updated_source = upstream / "desktop/bundle/codex-to-gemini/server.py"
    with updated_source.open("a", encoding="utf-8") as handle:
        handle.write("\n# Install test release update.\n")
    run(upstream, "git", "commit", "-am", "Update desktop bundle")
    client("update", "--target", "desktop")
    assert forward.read_bytes() == updated_source.read_bytes()

    without_reverse = read_json(agy_mcp)
    without_reverse["mcpServers"].pop(REVERSE)
    write_json(agy_mcp, without_reverse)
    sidecar.unlink()
    client("status", "--target", "desktop", code=1)
    client("sync", "--target", "desktop")
    assert read_json(agy_mcp)["mcpServers"] == agy_servers
    assert str(installed / "codex-to-gemini/bridge.py") in read_json(sidecar)["args"]

    protected_claude = read_json(claude_mcp)
    protected_claude["mcpServers"][REVERSE]["command"] = "/unrelated-claude-bridge"
    write_json(claude_mcp, protected_claude)
    before = snapshot(home)
    assert "conflict: Claude MCP" in client("sync", "--target", "desktop", code=1)
    assert snapshot(home) == before
    write_json(claude_mcp, {"mcpServers": claude_servers})

    disabled_mcp = read_json(agy_mcp)
    disabled_mcp["mcpServers"][REVERSE]["disabled"] = True
    write_json(agy_mcp, disabled_mcp)
    before = snapshot(home)
    client("status", "--target", "desktop", code=1)
    client("sync", "--target", "desktop", code=1)
    assert snapshot(home) == before

    disabled_mcp["mcpServers"][REVERSE].pop("disabled")
    write_json(agy_mcp, disabled_mcp)
    disabled_sidecar = read_json(agy_config)
    disabled_sidecar["sidecars"][SIDECAR]["enabled"] = False
    write_json(agy_config, disabled_sidecar)
    before = snapshot(home)
    client("sync", "--target", "desktop", code=1)
    assert snapshot(home) == before
    print("PASS: desktop detection, clone install, MCP registrations, Sidecar, update and conflict preservation")


if __name__ == "__main__":
    if sys.platform == "darwin":
        with TemporaryDirectory(prefix="team-desktop-test-") as temporary:
            exercise_install(Path(temporary).resolve())
    else:
        assert "desktop" not in sync.automatic_targets({}, {"codex": None, "agy": None, "cmux": None})
        print("SKIP: desktop installation test needs macOS")
