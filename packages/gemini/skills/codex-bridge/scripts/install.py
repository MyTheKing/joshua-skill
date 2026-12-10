#!/usr/bin/env python3
"""Register the optional headless Codex bridge for Antigravity."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile


def atomic_write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False, encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
        temp = fh.name
    os.replace(temp, path)


def update_mcp_file(path: Path, entries: dict[str, dict], uninstall: bool, dry_run: bool) -> str:
    if path.is_file():
        try:
            config = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON in {path}: {exc}") from None
        if not isinstance(config, dict):
            raise ValueError(f"Expected JSON object in {path}")
    else:
        if uninstall:
            return f"skip (not found): {path}"
        config = {}

    servers = config.get("mcpServers", {})
    if not isinstance(servers, dict):
        raise ValueError(f"Expected an MCP server object in {path}")
    original_servers = servers.copy()

    if uninstall:
        removed = [k for k, v in entries.items() if servers.get(k) == v]
        for k in removed:
            del servers[k]
        action = f"uninstall ({', '.join(removed) or 'none'})"
    else:
        for k, v in entries.items():
            if k in servers and servers[k] != v:
                raise ValueError(f"Existing {k} in {path} uses a different command. Kept existing configuration.")
            servers[k] = v
        action = f"register missing ({', '.join(entries.keys())})"

    if not dry_run and servers != original_servers:
        config["mcpServers"] = servers
        atomic_write_json(path, config)
    return f"{'[dry-run] ' if dry_run else ''}{action} -> {path}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=["antigravity"], default="antigravity")
    parser.add_argument("--home", type=Path, default=Path.home())
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--uninstall", action="store_true")
    args = parser.parse_args()
    server = Path(__file__).resolve().with_name("server.py")
    path = args.home / ".gemini" / "config" / "mcp_config.json"
    entries = {"codex-bridge": {"command": sys.executable, "args": [str(server)]}}
    print(update_mcp_file(path, entries, args.uninstall, args.dry_run))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
