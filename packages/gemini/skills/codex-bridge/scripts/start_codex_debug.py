#!/usr/bin/env python3
"""Cross-platform (macOS & Windows) Codex Desktop App debug-port launcher (port 9229)."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.request

IS_WINDOWS = os.name == "nt"


def port_ready(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2) as resp:
            return resp.status == 200
    except Exception:
        return False


def find_app() -> Path | None:
    override = os.environ.get("CODEX_APP")
    if override:
        p = Path(override).expanduser()
        return p if p.exists() else None

    if IS_WINDOWS:
        local_app = Path(os.environ.get("LOCALAPPDATA", ""))
        prog_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        candidates = [
            local_app / "Programs" / "Codex" / "Codex.exe",
            local_app / "Programs" / "ChatGPT" / "ChatGPT.exe",
            prog_files / "Codex" / "Codex.exe",
            prog_files / "ChatGPT" / "ChatGPT.exe",
        ]
        for cand in candidates:
            if cand.is_file():
                return cand
        return None

    for cand in (
        Path("/Applications/ChatGPT.app"),
        Path("/Applications/Codex.app"),
        Path.home() / "Applications" / "ChatGPT.app",
        Path.home() / "Applications" / "Codex.app",
    ):
        if cand.is_dir():
            return cand
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Start Codex Desktop App with remote debugging port enabled.")
    parser.add_argument("--port", type=int, default=int(os.environ.get("CODEX_DEBUG_PORT", "9229")))
    parser.add_argument("--force", action="store_true", help="Restart running Codex App without interactive confirmation")
    args = parser.parse_args()

    if port_ready(args.port):
        print(f"Debug port {args.port} is already ready. No restart needed.")
        return 0

    app = find_app()
    if not app:
        print("Could not find Codex / ChatGPT Desktop App. Set CODEX_APP env var to its path.", file=sys.stderr)
        return 1

    if not args.force:
        print(f"Codex Desktop App ({app}) needs to restart with --remote-debugging-port={args.port}.")
        print("Unsent input drafts may be lost.")
        ans = input("Continue? [y/N] ").strip().lower()
        if ans not in ("y", "yes"):
            print("Cancelled.")
            return 1

    if IS_WINDOWS:
        subprocess.run(["taskkill", "/IM", app.name, "/F"], capture_output=True)
        time.sleep(1.5)
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen([str(app), f"--remote-debugging-port={args.port}"], creationflags=flags)
    else:
        for name in ("ChatGPT", "Codex"):
            subprocess.run(["osascript", "-e", f'quit app "{name}"'], capture_output=True)
        time.sleep(2.0)
        subprocess.Popen(["open", "-a", str(app), "--args", f"--remote-debugging-port={args.port}"])

    for _ in range(30):
        if port_ready(args.port):
            print(f"Debug port {args.port} is ready!")
            return 0
        time.sleep(0.5)

    print(f"Timed out waiting for debug port {args.port}.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
