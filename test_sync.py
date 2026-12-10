"""Exercise install, Git update and conflict handling in a temporary user profile."""

import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

import sync

REPO = Path(__file__).resolve().parent


def run(directory, *command, code=0, env=None):
    result = subprocess.run(command, cwd=directory, env=env, text=True, capture_output=True)
    assert result.returncode == code, (command, result.stdout, result.stderr)
    return result.stdout


with TemporaryDirectory(prefix="team-config-test-") as temporary:
    work = Path(temporary)
    upstream = work / "upstream"
    checkout = work / "clone with spaces"
    home = work / "test profile"
    codex_home = work / "custom codex home"
    claude_home = work / "custom claude home"
    env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), CODEX_HOME=str(codex_home),
               CLAUDE_CONFIG_DIR=str(claude_home))
    shutil.copytree(REPO, upstream, ignore=shutil.ignore_patterns(".git", "__pycache__"))
    run(upstream, "git", "init", "-b", "main")
    run(upstream, "git", "config", "user.name", "Team Config Test")
    run(upstream, "git", "config", "user.email", "test@example.invalid")
    run(upstream, "git", "add", ".")
    run(upstream, "git", "commit", "-m", "Initial release")
    run(work, "git", "clone", str(upstream), str(checkout))

    def invoke(command, target, code=0, *, profile):
        options = []
        if command in ("sync", "update"):
            if target == "cmux":
                options = ["--collaboration", "enabled", "--cli-host", "cmux",
                           "--harness", "codex-cli", "--harness", "agy"]
                if shutil.which("claude"):
                    options.extend(("--harness", "claude-cli"))
            else:
                receiver = {"codex": "codex-cli", "antigravity": "agy", "claude": "claude-cli"}[target]
                options = ["--collaboration", "disabled", "--harness", receiver]
        return run(checkout, sys.executable, "sync.py", command, "--target", target, *options, code=code, env=profile)

    def client(command, target, code=0):
        return invoke(command, target, code, profile=env)

    detected = run(checkout, sys.executable, "sync.py", "detect", env=env)
    assert all(label in detected for label in ("Codex 应用", "Codex CLI", "Antigravity 应用", "agy", "Claude Code CLI", "cmux", "Orca"))
    assert not home.exists() and not codex_home.exists() and not claude_home.exists()
    run(checkout, sys.executable, "sync.py", "sync", code=2, env=env)
    assert not home.exists() and not codex_home.exists()
    run(checkout, sys.executable, "sync.py", "sync", "--target", "auto", code=1, env=env)
    assert not home.exists() and not codex_home.exists()
    workspace = work / "actual business folder"
    workspace.mkdir()
    desired = ["codex-desktop", "claude-cli", "antigravity-desktop"]
    selectors = [item for name in desired for item in ("--harness", name)]
    run(checkout, sys.executable, "sync.py", "init", "--workspace", str(workspace), *selectors, env=env)
    profile_file = home / ".local/share/codex-gemini-config/collaboration.json"
    profile = json.loads(profile_file.read_text())[str(workspace.resolve())]
    assert profile["harnesses"] == desired and profile["collaboration"] == "pending"
    assert profile["state"] == "recorded" and profile["setup_id"]
    assert set(profile["detection"]) == set(desired)
    assert not codex_home.exists() and not claude_home.exists()
    assert not (profile_file.parent / "desktop").exists()
    run(checkout, sys.executable, "sync.py", "sync", "--target", "auto", "--workspace", str(workspace), code=1, env=env)
    assert json.loads(profile_file.read_text())[str(workspace.resolve())] == profile
    with patch.dict(profile, collaboration="enabled"):
        targets = sync.installation_targets("auto", profile)
        assert set(targets) == {"desktop", "codex", "antigravity", "claude"}
    assert set(sync.installation_targets("auto", profile)) == {"codex", "antigravity", "claude"}

    app_home = work / "app discovery"
    desktop = app_home / "Applications/ChatGPT.app"
    cmux_app = app_home / "Applications/cmux.app"
    for bundle, identifier in ((desktop, "com.openai.codex"), (cmux_app, "com.cmuxterm.app")):
        plist = bundle / "Contents/Info.plist"
        plist.parent.mkdir(parents=True)
        plist.write_bytes(plistlib.dumps({"CFBundleIdentifier": identifier}))
    bundled_cmux = cmux_app / "Contents/Resources/bin/cmux"
    bundled_cmux.parent.mkdir(parents=True)
    bundled_cmux.touch(mode=0o755)
    with patch.object(sync.sys, "platform", "darwin"), patch.object(sync.Path, "home", return_value=app_home):
        apps = sync.mac_applications()
        assert apps["codex"] == desktop and apps["cmux"] == cmux_app
        with patch.object(sync.shutil, "which", return_value=None):
            binaries = sync.cmux_binaries(apps)
            assert binaries == {"codex": None, "agy": None, "claude": None, "cmux": str(bundled_cmux)}
            assert sync.automatic_targets({"codex": desktop}, binaries) == ("codex",)
            assert sync.automatic_targets({}, binaries) == ()
            binaries["claude"] = "/cli/claude"
            assert sync.automatic_targets({}, binaries) == ("claude",)
            assert sync.automatic_targets({}, binaries, desktop_ready=True) == ("desktop", "claude")
            binaries["agy"] = "/cli/agy"
            assert sync.automatic_targets({"codex": desktop}, binaries) == ("cmux", "codex")
            assert sync.automatic_targets({}, binaries, desktop_ready=True) == ("desktop", "cmux")
    print("PASS: read-only client discovery and user Applications lookup")

    assert "missing: team-workflow" in client("status", "codex", code=1)
    assert not codex_home.exists()
    assert "missing: team-workflow" in client("status", "claude", code=1)
    assert not claude_home.exists()
    claude_home.mkdir()
    claude_rule = claude_home / "CLAUDE.md"
    original_claude_rule = b"# Personal Claude instructions\n"
    claude_rule.write_bytes(original_claude_rule)
    old_skill = home / ".gemini/skills/screenwriting-master/SKILL.md"
    old_skill.parent.mkdir(parents=True)
    old_skill.write_text("My legacy skill", encoding="utf-8")
    retired = subprocess.run(
        [sys.executable, "sync.py", "sync", "--target", "gemini-cli"],
        cwd=checkout, env=env, text=True, capture_output=True,
    )
    assert retired.returncode == 2 and "--target antigravity" in retired.stderr, retired
    assert not (home / ".gemini/config").exists()
    former_skill = home / ".gemini/config/skills/screenwriting-master/SKILL.md"
    former_skill.parent.mkdir(parents=True)
    former_skill.write_text("Previously installed skill", encoding="utf-8")
    (former_skill.parent / sync.MARKER).write_text("previous digest", encoding="utf-8")
    roots = {
        "codex": (codex_home / "skills", {"team-workflow", "implementation-verification-loop", "codex-gemini-workflow", "gemini-read-write"}),
        "antigravity": (home / ".gemini/config/skills", {"team-workflow", "implementation-verification-loop", "gemini-codex-workflow", "codex-app-bridge", "codex-bridge", "screenwriting-master"}),
        "claude": (claude_home / "skills", {"team-workflow", "implementation-verification-loop", "claude-team-workflow"}),
    }
    for target, (root, names) in roots.items():
        assert "installed: team-workflow" in client("sync", target)
        assert {item.name for item in root.iterdir()} == names
        helper = Path("team-workflow/scripts/terminal.py")
        assert (root / helper).read_bytes() == (checkout / "skills" / helper).read_bytes()
        assert "current: team-workflow" in client("sync", target)
        client("status", target)

    codex_rule = codex_home / "AGENTS.md"
    gemini_rule = home / ".gemini/config/rules/gemini-codex-workflow.md"
    agy_activation = home / ".gemini/config/rules/team-workflow.md"
    helper_rule = gemini_rule.with_name("gemini-helper.md")
    assert (upstream / "packages/codex/rules/codex-AGENTS.snippet.md").read_bytes().strip() in codex_rule.read_bytes()
    assert gemini_rule.read_bytes().strip() == (upstream / "packages/gemini/rules/gemini-codex-workflow.md").read_bytes().strip()
    assert helper_rule.read_text().startswith("---\ntrigger: always_on")
    assert claude_rule.read_bytes().startswith(original_claude_rule)
    assert "claude-team-workflow" in claude_rule.read_text(encoding="utf-8")
    for startup_file in (codex_rule, agy_activation, claude_rule):
        assert sync.RULE in startup_file.read_text(encoding="utf-8")
    assert not (claude_home / ".claude.json").exists()
    for name, targets, source, expected in sync.load_skills():
        for target in targets:
            installed_skill = roots[target][0] / name
            assert sync.digest(installed_skill, installed=True) == expected
    with codex_rule.open("ab") as file:
        file.write(b"\nLocal instructions outside managed block.\n")
    package_rule = upstream / "packages/codex/rules/codex-AGENTS.snippet.md"
    marker = "<!-- codex-gemini-workflow:end -->"
    package_rule.write_text(package_rule.read_text().replace(marker, "Updated package rule.\n" + marker))

    workflow = upstream / "skills/team-workflow/SKILL.md"
    with workflow.open("a", encoding="utf-8") as file:
        file.write("\nNew team workflow.\n")
    run(upstream, "git", "add", ".")
    run(upstream, "git", "commit", "-m", "Update release")
    print("PASS: client selection and repeatable install")
    head = run(checkout, "git", "rev-parse", "HEAD")
    run(checkout, sys.executable, "sync.py", "update", "--target", "auto", code=1, env=env)
    assert run(checkout, "git", "rev-parse", "HEAD") == head
    assert "updated: team-workflow" in client("update", "codex")
    assert "updated: team-workflow" in client("update", "antigravity")
    assert "updated: team-workflow" in client("update", "claude")
    assert b"Updated package rule." in codex_rule.read_bytes()
    assert b"Local instructions outside managed block." in codex_rule.read_bytes()
    with gemini_rule.open("ab") as file:
        file.write(b"Local workflow rule edit.\n")
    assert "conflict: rule" in client("sync", "antigravity", code=1)
    assert gemini_rule.read_bytes().endswith(b"Local workflow rule edit.\n")
    installed = codex_home / "skills/team-workflow/SKILL.md"
    assert installed.read_bytes() == workflow.read_bytes()
    print("PASS: pull and update")

    with installed.open("a", encoding="utf-8") as file:
        file.write("\nMy local notes.\n")
    assert "conflict: team-workflow" in client("sync", "codex", code=1)
    assert b"My local notes." in installed.read_bytes()
    antigravity_root, _ = roots["antigravity"]
    custom_folders = antigravity_root / "team-workflow"
    shutil.rmtree(custom_folders)
    custom_folders.mkdir()
    (custom_folders / "SKILL.md").write_text("My own skill", encoding="utf-8")
    assert "conflict: team-workflow" in client("sync", "antigravity", code=1)
    assert (custom_folders / "SKILL.md").read_text(encoding="utf-8") == "My own skill"
    assert old_skill.read_text(encoding="utf-8") == "My legacy skill"
    assert former_skill.read_text(encoding="utf-8") == "Previously installed skill"
    assert "retired (kept): screenwriting-master" in client("status", "antigravity", code=1)
    print("PASS: preserve local edits and unmanaged skills")

    # Legacy activation block migration, surrounding-byte preservation, and conflict guards.
    mig_home = work / "migration profile"
    mig_codex = work / "migration codex"
    mig_claude = work / "migration claude"
    mig_env = dict(os.environ, HOME=str(mig_home), USERPROFILE=str(mig_home),
                   CODEX_HOME=str(mig_codex), CLAUDE_CONFIG_DIR=str(mig_claude))

    def mig(command, target, code=0):
        return invoke(command, target, code, profile=mig_env)

    codex_prefix, codex_suffix = b"# Codex prefix\r\n\r\n", b"\r\n\r\n# Codex suffix\r\n"
    claude_prefix, claude_suffix = b"# Claude prefix\n\n", b"\n\n# Claude suffix\n"
    agy_prefix, agy_suffix = b"\n# Antigravity user intro\n\n", b"\n\n# Antigravity tail note\n"
    legacy_codex = (f"{sync.RULE_BEGIN}\n## Codex 与 Gemini 协作\n\n{sync.LEGACY_RULE}\n{sync.RULE_END}").encode("utf-8")
    legacy_claude = (f"{sync.RULE_BEGIN}\n## 团队模型协作\n\n{sync.LEGACY_RULE}\n"
                     f"Claude 主控任务同时读取 `claude-team-workflow` Skill。\n{sync.RULE_END}").encode("utf-8")
    legacy_agy = (sync.ANTIGRAVITY_FRONTMATTER.encode("utf-8") + agy_prefix
                  + f"{sync.RULE_BEGIN}\n{sync.LEGACY_RULE}\n{sync.RULE_END}".encode("utf-8")
                  + agy_suffix)

    (mig_codex / "AGENTS.md").parent.mkdir(parents=True)
    (mig_codex / "AGENTS.md").write_bytes(codex_prefix + legacy_codex + codex_suffix)
    (mig_claude / "CLAUDE.md").parent.mkdir(parents=True)
    (mig_claude / "CLAUDE.md").write_bytes(claude_prefix + legacy_claude + claude_suffix)
    mig_agy_act = mig_home / ".gemini/config/rules/team-workflow.md"
    mig_agy_act.parent.mkdir(parents=True)
    mig_agy_act.write_bytes(legacy_agy)

    for target in ("codex", "antigravity", "claude"):
        assert "outdated: activation" in mig("status", target, code=1)
        assert "updated: activation" in mig("sync", target)
        assert "current: activation" in mig("status", target)

    codex_updated = (mig_codex / "AGENTS.md").read_bytes()
    assert codex_updated.startswith(codex_prefix + sync.RULE_BEGIN.encode("utf-8"))
    assert (sync.RULE_END.encode("utf-8") + codex_suffix) in codex_updated
    assert sync.RULE.encode("utf-8") in codex_updated
    assert all(kw in sync.RULE for kw in ("已登录网页", "本机操作", "交付", "深入分析或先动手前"))
    claude_updated = (mig_claude / "CLAUDE.md").read_bytes()
    assert claude_updated.startswith(claude_prefix) and claude_updated.endswith(claude_suffix)
    assert sync.RULE.encode("utf-8") in claude_updated
    agy_updated = mig_agy_act.read_bytes()
    assert agy_updated.startswith(sync.ANTIGRAVITY_FRONTMATTER.encode("utf-8") + agy_prefix)
    assert agy_updated.endswith(agy_suffix) and sync.RULE.encode("utf-8") in agy_updated

    # Refresh all three clients from the prior policy without altering surrounding text.
    for target, config in (("codex", mig_codex), ("claude", mig_claude), ("antigravity", mig_agy_act.parent.parent)):
        startup, block, legacy = sync.activation_spec(target, config)
        current = startup.read_bytes()
        previous_block = next(item for item in legacy if sync.PREVIOUS_RULE.encode() in item)
        previous = current.replace(block, previous_block)
        if target == "antigravity":
            previous = previous.replace(b"\n", b"\r\n")
            current = current.replace(b"\n", b"\r\n")
        startup.write_bytes(previous)
        assert "updated: activation" in mig("sync", target)
        assert "current: activation" in mig("status", target)
        assert startup.read_bytes() == current

    startup, block, legacy = sync.activation_spec("claude", mig_claude)
    for previous in (item for item in legacy if sync.RULE.encode() in item):
        startup.write_bytes(claude_updated.replace(block, previous))
        assert "updated: activation" in mig("sync", "claude")
        assert startup.read_bytes() == claude_updated

    # Conflict protection: inline markers, hand-edited block, duplicate/damaged markers, altered frontmatter, symlink.
    inline_example = b"Example: " + legacy_claude + b"\n"
    (mig_claude / "CLAUDE.md").write_bytes(inline_example)
    assert "conflict: activation" in mig("sync", "claude", code=1)
    assert (mig_claude / "CLAUDE.md").read_bytes() == inline_example

    inline_trailing = legacy_claude + b" trailing\n"
    (mig_claude / "CLAUDE.md").write_bytes(inline_trailing)
    assert "conflict: activation" in mig("sync", "claude", code=1)
    assert (mig_claude / "CLAUDE.md").read_bytes() == inline_trailing

    hand_edited = claude_updated.replace(sync.RULE.encode("utf-8"), b"Hand-edited constraint")
    (mig_claude / "CLAUDE.md").write_bytes(hand_edited)
    assert "conflict: activation" in mig("sync", "claude", code=1)
    assert (mig_claude / "CLAUDE.md").read_bytes() == hand_edited

    duplicate = codex_updated + b"\n" + legacy_codex + b"\n"
    (mig_codex / "AGENTS.md").write_bytes(duplicate)
    assert "conflict: activation" in mig("sync", "codex", code=1)
    assert (mig_codex / "AGENTS.md").read_bytes() == duplicate

    damaged = codex_updated.replace(sync.RULE_END.encode("utf-8"), b"", 1)
    (mig_codex / "AGENTS.md").write_bytes(damaged)
    assert "conflict: activation" in mig("sync", "codex", code=1)
    assert (mig_codex / "AGENTS.md").read_bytes() == damaged

    reversed_markers = b"# User\n" + sync.RULE_END.encode("utf-8") + b"\n" + sync.RULE_BEGIN.encode("utf-8") + b"\n"
    (mig_claude / "CLAUDE.md").write_bytes(reversed_markers)
    assert "conflict: activation" in mig("sync", "claude", code=1)
    assert (mig_claude / "CLAUDE.md").read_bytes() == reversed_markers

    agy_hand = agy_updated.replace(sync.RULE.encode("utf-8"), b"Hand-edited agy block")
    mig_agy_act.write_bytes(agy_hand)
    assert "conflict: activation" in mig("sync", "antigravity", code=1)
    assert mig_agy_act.read_bytes() == agy_hand

    agy_bad_trigger = agy_updated.replace(b"trigger: always_on", b"trigger: manual")
    mig_agy_act.write_bytes(agy_bad_trigger)
    assert "conflict: activation" in mig("sync", "antigravity", code=1)
    assert mig_agy_act.read_bytes() == agy_bad_trigger

    link_target = work / "outside-claude.md"
    link_target.write_bytes(b"# Do not touch\n")
    (mig_claude / "CLAUDE.md").unlink()
    (mig_claude / "CLAUDE.md").symlink_to(link_target)
    assert "conflict: activation" in mig("sync", "claude", code=1)
    assert (mig_claude / "CLAUDE.md").is_symlink() and link_target.read_bytes() == b"# Do not touch\n"
    print("PASS: legacy activation migration and conflict protection")

    # Symlinked Claude skills dir (~/.claude/skills -> ~/.mirasim/skills) must still write ~/.claude/CLAUDE.md.
    sym_home = work / "symlink claude home"
    mirasim_skills = sym_home / ".mirasim/skills"
    mirasim_skills.mkdir(parents=True)
    mirasim_claude_md = sym_home / ".mirasim/CLAUDE.md"
    mirasim_claude_md.write_bytes(b"# Mirasim own CLAUDE.md\n")
    default_claude_dir = sym_home / ".claude"
    default_claude_dir.mkdir(parents=True)
    (default_claude_dir / "skills").symlink_to(mirasim_skills)
    sym_env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CONFIG_DIR"}
    sym_env.update(HOME=str(sym_home), USERPROFILE=str(sym_home))
    out = invoke("sync", "claude", profile=sym_env)
    assert f"installed: activation {default_claude_dir / 'CLAUDE.md'}" in out
    assert (mirasim_skills / "team-workflow/SKILL.md").is_file()
    assert (mirasim_skills / "claude-team-workflow/SKILL.md").is_file()
    assert sync.RULE in (default_claude_dir / "CLAUDE.md").read_text(encoding="utf-8")
    assert mirasim_claude_md.read_bytes() == b"# Mirasim own CLAUDE.md\n"
    run(checkout, sys.executable, "sync.py", "status", "--target", "claude", env=sym_env)
    print("PASS: symlinked Claude skills dir keeps startup prompt in logical config dir")

    if "--cmux" in sys.argv:
        fresh_home = work / "fresh cmux profile"
        fresh_claude = work / "cmux Claude profile"
        env.update(HOME=str(fresh_home), USERPROFILE=str(fresh_home),
                   CODEX_HOME=str(fresh_home / "codex with spaces"), CLAUDE_CONFIG_DIR=str(fresh_claude))
        claude_detected = shutil.which("claude") is not None
        detected = run(checkout, sys.executable, "sync.py", "detect", env=env)
        assert "可安装的客户端配置\tcodex, antigravity" in detected
        assert "cmux 终端协作\t可安装" in detected and not fresh_home.exists()
        assert not fresh_claude.exists()
        auto_line = next(line for line in detected.splitlines() if line.startswith("检测到的安装组件\t"))
        assert "cmux" in auto_line.split("\t", 1)[1].split(", ")
        assert "missing: cmux bundle" in client("status", "cmux", code=1)
        local_skill = Path(env["CODEX_HOME"]) / "skills/team-workflow/SKILL.md"
        local_skill.parent.mkdir(parents=True)
        local_skill.write_text("Local skill", encoding="utf-8")
        partial = client("sync", "cmux", code=1)
        assert "conflict: team-workflow" in partial and "installed: cmux bundle" in partial
        assert "current: codex MCP team_cmux" in partial and "current: agy MCP team_cmux" in partial
        if claude_detected:
            assert "current: claude MCP team_cmux" in partial
            claude_config = fresh_claude / ".claude.json"
            document = json.loads(claude_config.read_text(encoding="utf-8"))
            assert document["mcpServers"]["team_cmux"]["type"] == "stdio"
            assert (fresh_claude / "skills/claude-team-workflow/SKILL.md").is_file()
            document["mcpServers"]["other-server"] = {"type": "stdio", "command": "/usr/bin/true", "args": []}
            claude_config.write_text(json.dumps(document), encoding="utf-8")
            assert "current: claude MCP team_cmux" in client("status", "cmux", code=1)
            assert json.loads(claude_config.read_text(encoding="utf-8")) == document
        assert local_skill.read_text(encoding="utf-8") == "Local skill"
        assert (fresh_home / ".gemini/config/skills/team-workflow/SKILL.md").is_file()
        local_skill.unlink()
        local_skill.parent.rmdir()
        bundle = fresh_home / ".local/share/codex-gemini-config/cmux"
        assert all(os.access(bundle / name, os.X_OK) for name in sync.CMUX_LAUNCHERS)
        client("sync", "cmux")
        client("status", "cmux")
        with (upstream / "cmux/manager.py").open("a", encoding="utf-8") as file:
            file.write("\n# Test bundle update.\n")
        run(upstream, "git", "commit", "-am", "Update cmux bundle")
        assert "updated: cmux bundle" in client("update", "cmux")
        assert (bundle / "manager.py").read_bytes() == (upstream / "cmux/manager.py").read_bytes()
        config = fresh_home / ".gemini/config/mcp_config.json"
        document = json.loads(config.read_text(encoding="utf-8"))
        agy_command = document["mcpServers"]["team_cmux"]["command"]
        document["mcpServers"]["team_cmux"]["command"] = "/my/custom/command"
        config.write_text(json.dumps(document), encoding="utf-8")
        assert "conflict: agy MCP team_cmux" in client("sync", "cmux", code=1)
        assert json.loads(config.read_text(encoding="utf-8")) == document
        if claude_detected:
            document["mcpServers"]["team_cmux"]["command"] = agy_command
            config.write_text(json.dumps(document), encoding="utf-8")
            claude_document = json.loads(claude_config.read_text(encoding="utf-8"))
            claude_document["mcpServers"]["team_cmux"]["command"] = "/my/claude/command"
            claude_config.write_text(json.dumps(claude_document), encoding="utf-8")
            assert "conflict: claude MCP team_cmux" in client("sync", "cmux", code=1)
            assert json.loads(claude_config.read_text(encoding="utf-8")) == claude_document
        print("PASS: cmux bundle install, real CLI registrations, update and conflict handling")
