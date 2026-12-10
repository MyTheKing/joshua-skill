"""Exercise standard AI client commands in isolated native TTYs."""

import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch

import sync

if os.name == "posix":
    import pty


REPO = Path(__file__).resolve().parent
CHECK = r'''
. "$HOOK"
for client in codex agy claude; do
    if typeset -f "$client" >/dev/null; then
        printf 'function:%s\n' "$client"
    fi
    "$client" --model 'two words'
done
'''


def executable(path, name):
    path.write_text(f"#!/bin/sh\nprintf '{name}:%s:%s\\n' \"$1\" \"$2\"\n", encoding="utf-8")
    path.chmod(0o755)


def run(shell, arguments, env, detached_stream=None, script=CHECK):
    options = [shell, *arguments, script]
    master, slave = pty.openpty()
    try:
        with subprocess.Popen(
            options, env=env,
            stdin=subprocess.DEVNULL if detached_stream == "stdin" else slave,
            stdout=subprocess.PIPE if detached_stream == "stdout" else slave,
            stderr=subprocess.PIPE if detached_stream == "stderr" else slave,
        ) as process:
            try:
                captured, error = process.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate()
                raise
            assert process.returncode == 0, (options, error)
        # macOS discards buffered output after the last open slave is closed.
        os.set_blocking(master, False)
        output = bytearray(captured or b"")
        while True:
            try:
                chunk = os.read(master, 4096)
            except BlockingIOError:
                break
            if not chunk:
                break
            output.extend(chunk)
        return [line for line in output.decode().splitlines()
                if line.startswith(("function:", "plain-", "cmux-"))]
    finally:
        os.close(slave)
        os.close(master)


def shell_routing(home):
    bin_directory = home / "command fixtures"
    bin_directory.mkdir()
    bundle = home / ".local/share/codex-gemini-config/cmux"
    bundle.mkdir(parents=True)
    hook = bundle / "shell.sh"
    shutil.copy2(REPO / "cmux/shell.sh", hook)
    for client in ("codex", "agy", "claude"):
        executable(bin_directory / client, f"plain-{client}")
        executable(bundle / f"{client}-cmux", f"cmux-{client}")

    env = dict(os.environ, HOME=str(home), ZDOTDIR=str(home), HOOK=str(hook),
               PATH=os.pathsep.join((str(bin_directory), "/usr/bin", "/bin")))
    env.pop("CMUX_WORKSPACE_ID", None)
    env.pop("CMUX_SURFACE_ID", None)
    workspace = {"CMUX_WORKSPACE_ID": "workspace:1"}
    surface = {"CMUX_SURFACE_ID": "surface:2"}
    plain = ["plain-codex:--model:two words", "plain-agy:--model:two words", "plain-claude:--model:two words"]
    wrapped = ["function:codex", "cmux-codex:--model:two words",
               "function:agy", "cmux-agy:--model:two words", "function:claude", "cmux-claude:--model:two words"]

    tested = []
    for name, flags in (("zsh", ["-fic"]), ("bash", ["--noprofile", "--norc", "-ic"])):
        shell = shutil.which(name)
        if shell is None:
            continue
        actual = run(shell, flags, {**env, **workspace, **surface})
        assert actual == wrapped, (name, actual)
        for identity in ({}, workspace, surface):
            assert run(shell, flags, {**env, **identity}) == plain, (name, identity)
        for stream in ("stdin", "stdout", "stderr"):
            assert run(shell, flags, {**env, **workspace, **surface}, stream) == plain, (name, stream)
        tested.append(name)
    assert tested, "zsh or bash is required for the cmux shell test"
    print(f"PASS: native cmux TTY routing and ordinary CLI fallback in {', '.join(tested)}")


def terminal_routing(home):
    binary_dir = home / "native-command"
    binary_dir.mkdir()
    codex = binary_dir / "codex"
    codex.write_text(
        '#!/bin/sh\nif [ "$1" = --help ]; then echo "$NATIVE_HELP"; exit; fi\n'
        'printf "plain-argv:<%s>\\n" "$@"\n'
    )
    codex.chmod(0o755)
    installed = home / ".codex/skills/team-workflow/scripts"
    installed.mkdir(parents=True)
    shutil.copyfile(REPO / "skills/team-workflow/scripts/terminal.sh", installed / "terminal.sh")
    hook = home / "terminal-hook.sh"
    hook.write_text(sync.TERMINAL_SHELL_HOOK)
    env = {"HOME": str(home), "ZDOTDIR": str(home), "HOOK": str(hook),
           "TERM_PROGRAM": "Apple_Terminal", "NATIVE_HELP": "--no-daemon",
           "PATH": os.pathsep.join((str(binary_dir), "/usr/bin", "/bin"))}
    for name, flags in (("zsh", ["-fic"]), ("bash", ["--noprofile", "--norc", "-ic"])):
        shell = shutil.which(name)
        if not shell:
            continue

        def check(command, expected, *, before="", setup=None):
            script = before + '\n. "$HOOK"\n' + command
            actual = run(shell, flags, env | (setup or {}), script=script)
            assert actual == expected, (name, command, before, setup, actual)

        native = ["plain-argv:<--no-daemon>", "plain-argv:<two words>"]
        check('codex "two words"', native)
        check('codex --no-daemon "two words"', native)
        check('codex -- "--no-daemon"', ["plain-argv:<--no-daemon>", "plain-argv:<-->", "plain-argv:<--no-daemon>"])
        for setup in ({"TERM_PROGRAM": "other"}, {"ORCA_TERMINAL_HANDLE": "t1"},
                      {"CMUX_SURFACE_ID": "s1"}, {"NATIVE_HELP": "old cli"}):
            check('codex "two words"', ["plain-argv:<two words>"], setup=setup)
        check('eval codex', ["plain-alias"], before='alias codex="echo plain-alias"')
        check('codex', ["plain-function"], before='codex() { echo plain-function; }')
    print("PASS: ordinary Terminal codex routing, existing overrides and legacy CLI fallback")


def install_shell_hook(home):
    zdotdir = home / "zsh config"
    zdotdir.mkdir()
    zshrc = zdotdir / ".zshrc"
    original = b"# User aliases without a final newline"
    zshrc.write_bytes(original)
    env = {"HOME": str(home), "SHELL": "/bin/zsh", "ZDOTDIR": str(zdotdir)}
    hook = sync.CMUX_SHELL_HOOK.encode()
    with patch.dict(os.environ, env, clear=True):
        assert not sync.cmux_shell_hook(False)
        assert zshrc.read_bytes() == original
        assert sync.cmux_shell_hook(True)
        assert zshrc.read_bytes() == original + b"\n" + hook + b"\n"
        installed_at = zshrc.stat().st_mtime_ns
        assert sync.cmux_shell_hook(False) and sync.cmux_shell_hook(True)
        assert zshrc.stat().st_mtime_ns == installed_at
        assert not (home / ".zshrc").exists()

        partial = original + b"\n" + sync.CMUX_HOOK_BEGIN.encode() + b"\n"
        zshrc.write_bytes(partial)
        assert not sync.cmux_shell_hook(True)
        assert zshrc.read_bytes() == partial

    profile = home / ".profile"
    bashrc = home / ".bashrc"
    profile.write_bytes(original)
    bashrc.write_bytes(original + b"\n")
    with patch.dict(os.environ, {"HOME": str(home), "SHELL": "/bin/bash"}, clear=True):
        assert not sync.cmux_shell_hook(False)
        assert sync.cmux_shell_hook(True)
        assert all(path.read_bytes() == original + b"\n" + hook + b"\n" for path in (profile, bashrc))
        assert not (home / ".bash_profile").exists()
        assert sync.cmux_shell_hook(False) and sync.cmux_shell_hook(True)
        assert all(path.read_bytes().count(hook) == 1 for path in (profile, bashrc))
    print("PASS: cmux startup hook preserves existing config and detects managed conflicts")


if __name__ == "__main__":
    if os.name == "posix":
        with TemporaryDirectory(prefix="cmux shell test ") as temporary:
            home = Path(temporary).resolve()
            shell_routing(home)
            terminal_routing(home)
            install_shell_hook(home)
    else:
        print("SKIP: cmux shell test needs a POSIX terminal")
