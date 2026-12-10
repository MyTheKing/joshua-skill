"""Exercise the Terminal.app dispatch and receipt boundary without activating Terminal."""

import importlib.util
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest
from unittest.mock import patch


HELPER = Path(__file__).resolve().parent / "skills/team-workflow/scripts/terminal.py"
spec = importlib.util.spec_from_file_location("team_terminal", HELPER)
terminal = importlib.util.module_from_spec(spec)
spec.loader.exec_module(terminal)


class NativeTerminalTest(unittest.TestCase):
    def test_host_requires_a_local_terminal_ancestor(self):
        tree = (
            "11 12 ?? /usr/bin/python3\n12 10 ?? /opt/homebrew/bin/claude\n10 9 ttys003 /bin/zsh\n"
            "9 8 ttys003 login\n8 1 ?? /System/Applications/Utilities/Terminal.app/Contents/MacOS/Terminal\n"
        )
        with (
            patch.dict(os.environ, {"TERM_PROGRAM": "Apple_Terminal"}, clear=True),
            patch.object(terminal.sys, "platform", "darwin"),
            patch.object(os, "getpid", return_value=11),
            patch.object(subprocess, "check_output", return_value=tree) as ps,
        ):
            self.assertEqual(terminal.caller(), "/dev/ttys003:9")
            for marker in ("CMUX_SURFACE_ID", "ORCA_TERMINAL_HANDLE"):
                with patch.dict(os.environ, {marker: "inside"}), self.assertRaises(ValueError):
                    terminal.caller()
            ps.return_value = tree.replace("9 8 ttys003 login", "9 8 ttys003 /Applications/cmux.app/Contents/MacOS/cmux")
            with self.assertRaises(ValueError):
                terminal.caller()
            ps.return_value = "11 1 ?? /usr/bin/python3\n"
            with self.assertRaises(ValueError):
                terminal.caller()

    def test_original_window_receives_only_its_completed_task(self):
        message = "Return these literally: ' \" $HOME ; &\nsecond line"
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp, "project ' *").resolve()
            project.mkdir()
            with (
                patch.dict(os.environ, {}, clear=True),
                patch.object(Path, "home", return_value=Path(temp)),
                patch.object(Path, "cwd", return_value=project) as cwd,
                patch.object(terminal.shutil, "which", return_value="/usr/bin/true"),
                patch.object(terminal, "caller", return_value="/dev/ttys003:9") as caller,
                patch.object(terminal, "terminal", return_value="423 /dev/ttys004") as host,
            ):
                receipt = terminal.dispatch("agy", message, read_only=True)
                task = receipt["id"]
                self.assertEqual(receipt["state"], "started")
                launch = host.call_args.args[1]
                self.assertNotIn(message, launch)
                self.assertEqual(shlex.split(launch)[-3:], ["worker", "--task", task])
                self.assertEqual(host.call_args.args[2], "/dev/ttys003")
                host.return_value = "OPEN\nDo you trust the contents of this project?"
                self.assertEqual(terminal.read_task(task)["state"], "awaiting_input")
                host.return_value = ""
                self.assertEqual(terminal.read_task(task)["state"], "closed")
                with self.assertRaises(ValueError):
                    terminal.dispatch("agy", "review", read_only=True, trust_project=True)
                caller.return_value = "/dev/ttys004:22"
                with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run:
                    terminal.worker(task)
                    argv = run.call_args.args[0]
                    self.assertIn("--sandbox", argv)
                    self.assertIn("--mode", argv)
                    self.assertIn("--prompt-interactive=" + message, argv[-1])
                    self.assertEqual(run.call_args.kwargs["cwd"], str(project))
                    self.assertEqual(run.call_args.kwargs["env"]["TEAM_TERMINAL_READ_ONLY"], "1")
                with self.assertRaises(ValueError):
                    terminal.read_task(task)
                caller.return_value = "/dev/ttys003:9"
                cwd.return_value = project.parent
                with self.assertRaises(ValueError):
                    terminal.read_task(task)
                cwd.return_value = project
                tag = task.replace("-", "")
                host.return_value = "OPEN\n" + argv[-1] + "\nREPLY-" + tag + "\npartial"
                self.assertEqual(terminal.read_task(task)["state"], "exited")
                host.return_value += "\nEND-" + tag
                self.assertEqual(terminal.read_task(task)["reply"], "partial")
                host.assert_called_with(terminal.HISTORY, "423", "/dev/ttys004")
                host.return_value = ""
                self.assertEqual(terminal.read_task(task)["state"], "done")
                with patch.dict(os.environ, {"TEAM_TERMINAL_READ_ONLY": "1"}), self.assertRaises(ValueError):
                    terminal.dispatch("codex", "write changes")
                host.side_effect = ValueError("Apple Events permission denied")
                rejected = terminal.dispatch("codex", "review")
                self.assertEqual(rejected["state"], "failed")
                self.assertEqual(terminal.read_task(rejected["id"])["state"], "failed")

    def test_claude_and_codex_tasks_use_distinct_windows_and_parent_receipts(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp).resolve()
            project = home / "project"
            project.mkdir()
            config = home / "Claude work profile"
            with (
                patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(config)}, clear=True),
                patch.object(Path, "home", return_value=home),
                patch.object(Path, "cwd", return_value=project) as cwd,
                patch.object(terminal.shutil, "which", side_effect=lambda name: "/test/bin/" + name),
                patch.object(terminal, "caller", return_value="/dev/ttys003:9") as caller,
                patch.object(terminal, "terminal", side_effect=["421 /dev/ttys004", "422 /dev/ttys005"]) as host,
            ):
                claude = terminal.dispatch("claude", "Check exact wording", read_only=True)
                codex = terminal.dispatch("codex", "Review the code", read_only=True)
                self.assertNotEqual(claude["id"], codex["id"])
                self.assertNotEqual(claude["window"], codex["window"])
                with self.assertRaises(ValueError):
                    terminal.dispatch("claude", "Do not bypass native trust", trust_project=True)

                caller.return_value = "/dev/ttys004:22"
                with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run:
                    terminal.worker(claude["id"])
                argv = run.call_args.args[0]
                self.assertEqual(argv[0], "/test/bin/claude")
                self.assertEqual(argv[argv.index("--permission-mode") + 1], "plan")
                self.assertEqual(argv[argv.index("--tools") + 1], "Read,Glob,Grep")
                self.assertEqual(argv[argv.index("--disallowedTools") + 1], "mcp__*")
                self.assertIn("--strict-mcp-config", argv)
                self.assertEqual(argv[-2], "--")
                self.assertTrue(argv[-1].startswith("Check exact wording\n"))
                env = run.call_args.kwargs["env"]
                self.assertEqual(env["CLAUDE_CONFIG_DIR"], str(config))
                self.assertEqual(env[terminal.PROJECT_ENV], str(project))
                self.assertEqual(env[terminal.READ_ONLY_ENV], "1")
                with patch.dict(os.environ, env):
                    with self.assertRaises(ValueError):
                        terminal.dispatch("agy", "Do not escalate")
                    cwd.return_value = home
                    with self.assertRaises(ValueError):
                        terminal.dispatch("agy", "Do not leave the project", read_only=True)
                    cwd.return_value = project
                    host.side_effect = ["423 /dev/ttys006"]
                    nested = terminal.dispatch("agy", "Read within the same project", read_only=True)
                    self.assertEqual(nested["cwd"], str(project))
                with self.assertRaises(ValueError):
                    terminal.read_task(codex["id"])

                caller.return_value = "/dev/ttys003:9"
                host.side_effect = None
                tags = [data["id"].replace("-", "") for data in (claude, codex)]
                host.return_value = "OPEN\nREPLY-" + tags[0] + "\nClaude completed\nEND-" + tags[0]
                self.assertEqual(terminal.read_task(claude["id"])["reply"], "Claude completed")
                self.assertEqual(terminal.read_task(codex["id"])["state"], "running")
                with self.assertRaises(ValueError):
                    terminal.read_task(nested["id"])


if __name__ == "__main__":
    unittest.main()
