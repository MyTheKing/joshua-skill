#!/usr/bin/env python3
"""Install or remove the Codex skill and its Antigravity Sidecar."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parent
SKILL = "gemini-read-write"
SIDECAR = "codex-conversation-bridge"
BRIDGE = "scripts/bridge.py"
FILES = (
    "SKILL.md",
    BRIDGE,
    "scripts/open_cli.applescript",
    "scripts/launch_cli.py",
    "scripts/read_transcript.py",
    "scripts/test_bridge.py",
    "scripts/test_read_transcript.py",
)


def check_path(home, path):
    for part in path.relative_to(home).parts:
        home = home / part
        if home.is_symlink():
            raise ValueError(f"Target path contains a symbolic link: {home}")


def write_new(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    output = path.open("xb")
    try:
        with output:
            output.write(content)
    except OSError:
        path.unlink()
        raise


def check_sidecar(home, config, definition, bridge, uninstall):
    check_path(home, config)
    check_path(home, definition)
    if definition.exists():
        expected = json.loads((ROOT / "sidecar.template.json").read_bytes())
        installed = json.loads(definition.read_bytes())
        expected["command"] = sys.executable
        expected["args"][0] = str(bridge)
        if uninstall and isinstance(installed, dict):
            command = installed.get("command")
            if isinstance(command, str) and Path(command).is_absolute():
                expected["command"] = command
        if installed != expected:
            raise ValueError(f"Existing Sidecar definition conflicts at {definition}")

    original = config.read_bytes() if config.exists() else None
    data = json.loads(original) if original is not None else {}
    sidecars = data.get("sidecars", {}) if isinstance(data, dict) else None
    if not isinstance(sidecars, dict) or not isinstance(sidecars.get(SIDECAR, {}), dict):
        raise ValueError(f"Expected a Sidecar configuration object in {config}")
    return original, data


def remove_sidecar(config, definition, original, data):
    if SIDECAR in data.get("sidecars", {}):
        del data["sidecars"][SIDECAR]
        output = tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=config.parent, delete=False
        )
        temporary = Path(output.name)
        try:
            with output:
                json.dump(data, output, ensure_ascii=False, indent=2)
                output.write("\n")
            if config.read_bytes() != original:
                raise ValueError("Antigravity configuration changed. Retry uninstallation.")
            temporary.replace(config)
        finally:
            temporary.unlink(missing_ok=True)
    definition.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path.home(), help="Override the target home")
    parser.add_argument("--dry-run", action="store_true", help="Check and preview without writing")
    parser.add_argument("--skip-sidecar", action="store_true", help="Manage only the Codex skill")
    parser.add_argument("--uninstall", action="store_true", help="Remove the skill and Sidecar registration")
    args = parser.parse_args()

    home = args.home.expanduser().resolve()
    skill = home / ".codex" / "skills" / SKILL
    bridge = skill / BRIDGE
    config = home / ".gemini" / "config" / "config.json"
    definition = config.parent / "sidecars" / SIDECAR / "sidecar.json"
    try:
        contents = {}
        for relative in FILES:
            target = skill / relative
            check_path(home, target)
            content = (ROOT / SKILL / relative).read_bytes()
            if target.exists() and target.read_bytes() != content:
                raise ValueError(f"Existing skill file differs at {target}")
            contents[target] = content

        prefix = "[dry-run] " if args.dry_run else ""
        action = "Remove" if args.uninstall else "Install"
        if not args.skip_sidecar:
            original, data = check_sidecar(home, config, definition, bridge, args.uninstall)
            print(f"{prefix}{action} Sidecar: {definition}")
            print(f"{prefix}Update registration: {config}")
        print(f"{prefix}{action} skill: {skill}")
        if args.dry_run:
            return 0

        if args.uninstall:
            if not args.skip_sidecar:
                remove_sidecar(config, definition, original, data)
            for target in contents:
                target.unlink(missing_ok=True)
            for directory in (bridge.parent, skill):
                if directory.is_dir() and not any(directory.iterdir()):
                    directory.rmdir()
            return 0

        for target, content in contents.items():
            if not target.exists():
                write_new(target, content)
        if not args.skip_sidecar:
            if original is None:
                write_new(config, b"{}\n")
            env = os.environ | {"HOME": str(home), "USERPROFILE": str(home)}
            subprocess.run([sys.executable, str(bridge), "install"], env=env, check=True)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
