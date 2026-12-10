#!/usr/bin/env python3
"""Install the Gemini side from this repository."""
from pathlib import Path
import subprocess
import sys

if __name__ == "__main__":
    sync = Path(__file__).resolve().parents[2] / "sync.py"
    raise SystemExit(subprocess.call([sys.executable, str(sync), "sync", "--target", "antigravity", *sys.argv[1:]]))
