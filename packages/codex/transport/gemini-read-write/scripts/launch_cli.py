#!/usr/bin/env python3
"""Start a collaborator in the current foreground terminal tab."""

import argparse
import os
from pathlib import Path
import shutil
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", choices=("agy", "codex", "gemini"),
                        help="Use agy for Google personal accounts; gemini is the legacy client.")
    parser.add_argument("workdir", type=Path)
    parser.add_argument("--prompt-file", type=Path, help="Optional UTF-8 task brief")
    parser.add_argument("--read-only", action="store_true", help="Start in read-only mode")
    args = parser.parse_args()

    if not all(stream.isatty() for stream in (sys.stdin, sys.stdout, sys.stderr)):
        parser.error("Run this in the foreground terminal tab, with no redirected streams.")
    if os.name == "posix" and os.tcgetpgrp(sys.stdin.fileno()) != os.getpgrp():
        parser.error("Run this from the terminal's foreground shell.")
    if sys.platform == "darwin" and os.environ.get("TERM_PROGRAM") != "Apple_Terminal":
        parser.error("Open a tab in macOS Terminal.app and run this command there.")

    try:
        workdir = args.workdir.expanduser().resolve(strict=True)
        if not workdir.is_dir():
            parser.error("The working directory must be a directory.")
        prompt = args.prompt_file.expanduser().read_text(encoding="utf-8") if args.prompt_file else ""
    except (OSError, UnicodeError) as error:
        parser.error(str(error))
    if args.prompt_file and (not prompt.strip() or "\0" in prompt):
        parser.error("The task brief must be nonempty and cannot contain NUL.")

    executable = shutil.which(args.target)
    if not executable:
        parser.error(f"The official {args.target} CLI was not found on PATH.")
    command = [executable]
    if args.target == "codex":
        command.append("--no-alt-screen")
        if args.read_only:
            command.extend(("--sandbox", "read-only"))
        if prompt:
            command.extend(("--", prompt))
    else:
        if args.read_only:
            command.extend(("--mode", "plan") if args.target == "agy" else ("--approval-mode", "plan"))
        if prompt:
            command.append(f"--prompt-interactive={prompt}")

    os.chdir(workdir)
    os.execv(executable, command)


if __name__ == "__main__":
    main()
