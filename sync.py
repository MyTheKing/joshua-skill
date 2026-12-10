"""Install team Skills and the cmux and desktop collaboration tools."""

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import collaboration
import desktop_setup

REPO = Path(__file__).resolve().parent
DESKTOP_TARGETS = ("codex", "antigravity")
TARGETS = (*DESKTOP_TARGETS, "claude")
CLI_TARGETS = {"codex": "codex", "agy": "antigravity", "claude": "claude"}
INSTALL_TARGETS = (*TARGETS, "cmux", "desktop", "auto")
MARKER = ".team-config-digest"
CMUX_SERVER = "team_cmux"
CMUX_LAUNCHERS = ("codex-cmux", "agy-cmux", "claude-cmux")
CMUX_FILES = ("manager.py", "shell.sh", *CMUX_LAUNCHERS)
CMUX_HOOK_BEGIN = "# codex-gemini-config cmux begin"
CMUX_HOOK_END = "# codex-gemini-config cmux end"
CMUX_SHELL_HOOK = f"""{CMUX_HOOK_BEGIN}
if [ -r "$HOME/.local/share/codex-gemini-config/cmux/shell.sh" ]; then
    . "$HOME/.local/share/codex-gemini-config/cmux/shell.sh"
fi
{CMUX_HOOK_END}"""
TERMINAL_SHELL_HOOK = """# codex-gemini-config Terminal.app begin
if [ -r "${CODEX_HOME:-$HOME/.codex}/skills/team-workflow/scripts/terminal.sh" ]; then
    . "${CODEX_HOME:-$HOME/.codex}/skills/team-workflow/scripts/terminal.sh"
fi
# codex-gemini-config Terminal.app end"""
RULE_BEGIN = "<!-- codex-gemini-config:begin -->"
RULE_END = "<!-- codex-gemini-config:end -->"
LEGACY_RULE = (
    "收到项目开发、写作或审查任务时，先读取已安装的 `team-workflow` Skill。"
    "按当前入口和实际会话配置主动安排协作、接收回执与独立复核。"
)
PREVIOUS_RULE = (
    "接到开发、写作、审查、已登录网页、本机操作或交付等任务后、深入分析或先动手前，必须先读取已安装的 `team-workflow` Skill，"
    "按交付物核对自身专长与盲区、其他候选端特长及本轮可用条件（实际型号、工具、权限、入口与授权）。\n"
    "即使本端能做，只要另一端对可独立验收产物更合适且通道与授权符合，就主动交它执行或请其提供独立判断，由主控负责整合验证与另一会话独立复核（受限时按 `team-workflow` 保底）。\n"
    "团队既有三端分工（Codex 后端／测试／复核、Gemini 设计／前端／文案、Claude 比较／协调／集成）仅作线索，禁止凭自信把所有活全揽过来，也禁止凭客户端或模型名字代替实际核验。"
)
RULE = (
    "接到开发、写作、审查、已登录网页、本机操作或交付等任务后、深入分析或先动手前，先读 `team-workflow` Skill（已安装时）并核对实际能力。\n"
    "Codex 桌面、Codex CLI、Antigravity 桌面、agy、Claude Code CLI 等都是可独立主控的客户端（harness）。"
    "以实际会话的工具、权限、登录、配额和连接选协作入口；底层模型单独核对，未知就标未知。Claude CLI 运行 GPT 时仍按 Claude CLI 的实际能力选路。\n"
    "本端能做完并验收，默认自己做；只有专业判断、独立证据、专用工具或并行能带来明确收益时才分工，用户指定分工和项目明确要求的独立复核照办。"
    "真正受阻时，先查已授权的其他客户端或入口能否接手受阻步骤，并继续能独立完成的部分。\n"
    "按当前电脑／工作区记录候选客户端和入口的已核实状态与原因（可用、未安装、已安装但暂不可用、未获授权、待确认），区分单一路径故障和整端不可用。"
    "需要某端且无法自行确定可用性或授权时，问用户「这台电脑可以使用〔客户端／入口〕来做〔受阻步骤〕吗？」。"
    "确认不能用就标记并说明已完成与待办，提醒用户可用后告诉你；收到通知后重新核验，从原未完成步骤继续。"
)
ANTIGRAVITY_FRONTMATTER = (
    "---\n"
    "trigger: always_on\n"
    "description: 团队双模型协作工作流\n"
    "---\n"
)
ANTIGRAVITY_FRONTMATTERS = (
    ANTIGRAVITY_FRONTMATTER.encode("utf-8"),
    ANTIGRAVITY_FRONTMATTER.replace("\n", "\r\n").encode("utf-8"),
)
# Known unmarked installations: the v5/v6 exports and the subsequent host-routing revision.
LEGACY_SKILLS = {
    "codex-app-bridge": ("8aa088113c7c2a1f711916ae7e2421952f71fc9174123b0f3f755fff0751fe46",),
    "codex-bridge": ("2d3b0c410ee6283c6fe7b5470d1de0be65a7590823360123d737d42846a55e2b",),
    "codex-gemini-workflow": ("c81af98ccc24f0c97626196b7d14597a435df38226279eb0094f6a1ad066546a", "0062e2cac624494d20cd6fe3047a49e58abd26c9eaf4abaf821bfd0a2686d745"),
    "gemini-codex-workflow": ("2a78dc337c030a0bc171759d06d23a67adda2d9957acc4e2e59a09e1d9546446", "21d14ef3adf33de44420dc1b3fe0215412bf5ace72d774a9591f5460e01c1e88"),
    "gemini-read-write": ("fb6cb23c03f93e7ad348f5c036be6a17b9a489d3ef43112b2489dadbe195f74f", "d07c7272efec972cd36d416e1f6e13858159fd5b595a253b95feb7c1426f5049"),
}
LEGACY_RULES = {
    "codex-AGENTS.snippet.md": ("ef38968078a35f747e7216ac5d5c3a1b188c74405bced14d0ed1670f6c9583d7", "4abb72b0c3feedfd88bc9e269f30ed1000306b0697f8a1364c62849c26bdd1be"),
    "gemini-codex-workflow.md": ("6c59f711fe49d7d9cd74da5c75db5c149998600609135b8fc031b6c1444b36d1", "a62cfee7cd22da905d89d79c32f7a76d5b509311bebce0554c252388ee6b66c3"),
}
MAC_BUNDLES = {
    "codex": ("com.openai.codex", ("Codex.app", "ChatGPT.app")),
    "antigravity": ("com.google.antigravity", ("Antigravity.app",)),
    "cmux": ("com.cmuxterm.app", ("cmux.app",)),
    "orca": ("com.stablyai.orca", ("Orca.app",)),
}


def claude_config_dir():
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude").expanduser()


def config_root(target):
    home = Path.home()
    return {
        "codex": Path(os.environ.get("CODEX_HOME") or home / ".codex").expanduser(),
        "antigravity": home / ".gemini" / "config",
        "claude": claude_config_dir(),
    }[target]


def skill_root(target):
    return config_root(target) / "skills"


def mac_applications():
    applications = {}
    if sys.platform != "darwin":
        return applications
    for name, (bundle_id, filenames) in MAC_BUNDLES.items():
        for root in (Path.home() / "Applications", Path("/Applications")):
            for filename in filenames:
                bundle = root / filename
                try:
                    with (bundle / "Contents/Info.plist").open("rb") as file:
                        info = plistlib.load(file)
                except (OSError, ValueError, plistlib.InvalidFileException):
                    continue
                if isinstance(info, dict) and info.get("CFBundleIdentifier") == bundle_id:
                    applications.setdefault(name, bundle)
    return applications


def cmux_binaries(applications):
    binaries = {name: shutil.which(name) for name in ("cmux", *CLI_TARGETS)}
    if not binaries["cmux"] and "cmux" in applications:
        bundled = applications["cmux"] / "Contents/Resources/bin/cmux"
        if bundled.is_file() and os.access(bundled, os.X_OK):
            binaries["cmux"] = str(bundled)
    return binaries


def available_cli(binaries):
    return [name for name in CLI_TARGETS if binaries.get(name)]


def detected_harnesses():
    apps = mac_applications()
    binaries = cmux_binaries(apps)
    executables = {harness: binaries[name] for name, harness in collaboration.CLI_HARNESSES.items()}
    return {**executables, **{f"{name}-desktop": apps.get(name) for name in DESKTOP_TARGETS}}


def detected_targets(applications, binaries):
    return tuple(
        target for executable, target in CLI_TARGETS.items()
        if target in applications or binaries.get(executable)
    )


def desktop_dependencies(applications, binaries, apps=DESKTOP_TARGETS, *, forward_for_codex=True):
    if sys.platform != "darwin":
        return None, "桌面双向桥当前支持 macOS"
    missing_apps = [name for name in apps if name not in applications]
    if missing_apps:
        return None, "缺少桌面应用 " + ", ".join(missing_apps)
    codex_app = applications.get("codex")
    resources = codex_app / "Contents/Resources" if codex_app else None
    codex = binaries["codex"] or (resources and shutil.which(str(resources / "codex-cli/bin/codex")))
    if forward_for_codex and not codex:
        return None, "缺少可运行的 Codex CLI"
    if "codex" not in apps:
        return (codex, None), ""
    bundled_node = resources and shutil.which(str(resources / "cua_node/bin/node"))
    for node in (shutil.which("node"), bundled_node):
        if node:
            try:
                version = re.fullmatch(r"v(\d+)\.\d+\.\d+(?:[-+].*)?", client_command(node, "--version").strip())
            except (OSError, ValueError, subprocess.SubprocessError):
                continue
            if version and int(version[1]) >= 22:
                return (codex, node), ""
    return None, "缺少 Node.js 22 或更新版本（支持应用内可用的 Node.js）"


def automatic_targets(applications, binaries, desktop_ready=None):
    if desktop_ready is None:
        desktop_ready = desktop_dependencies(applications, binaries)[0] is not None
    targets = []
    covered = set()
    if desktop_ready:
        targets.append("desktop")
        covered.update(DESKTOP_TARGETS)
    participants = available_cli(binaries)
    if sys.platform == "darwin" and binaries.get("cmux") and len(participants) >= 2:
        targets.append("cmux")
        covered.update(CLI_TARGETS[name] for name in participants)
    targets.extend(target for target in detected_targets(applications, binaries) if target not in covered)
    return tuple(targets)


def detect():
    apps = mac_applications()
    binaries = cmux_binaries(apps)
    desktop, desktop_problem = desktop_dependencies(apps, binaries)
    entries = (
        ("Codex 应用", apps.get("codex"), "codex"),
        ("Codex CLI", binaries["codex"], "codex"),
        ("Antigravity 应用", apps.get("antigravity"), "antigravity"),
        ("agy", binaries["agy"], "antigravity"),
        ("Claude Code CLI", binaries["claude"], "claude"),
        ("cmux", apps.get("cmux") or binaries["cmux"], "cmux 终端协作"),
        ("Orca", apps.get("orca"), "按 Orca 内使用的客户端选择配置"),
    )
    for label, path, target in entries:
        print(f"{label}\t已检测到\t{target}\t{path}" if path else f"{label}\t未检测到")
    print("可安装的客户端配置\t" + (", ".join(detected_targets(apps, binaries)) or "无"))
    print("检测到的安装组件\t" + (", ".join(automatic_targets(apps, binaries, desktop is not None)) or "无"))
    if sys.platform == "darwin":
        participants = available_cli(binaries)
        joined = ", ".join(participants)
        print("Terminal.app 新窗口协作\t" + (
            f"可用（{joined}）" if len(participants) >= 2 else "至少需要两个受支持的客户端 CLI"
        ))
        print("cmux 终端协作\t" + (
            f"可安装（{joined}，包含 Skills 及 MCP）" if binaries["cmux"] and len(participants) >= 2
            else "需要可用的 cmux 和至少两个受支持的客户端 CLI"
        ))
    else:
        print("cmux 终端协作\t需要 macOS。本次仅检测 PATH 中的命令行入口。")
    print("桌面双向协作\t" + (desktop_problem if not desktop else "可安装（包含两条桥接及客户端注册）"))
    if desktop:
        print(f"桌面注册依赖\tCodex CLI {desktop[0]}\tNode.js {desktop[1]}")


def digest(folder, installed=False):
    manifest = {}
    for item in sorted(folder.rglob("*")):
        relative = item.relative_to(folder).as_posix()
        if item.is_symlink() or not (item.is_dir() or item.is_file()):
            raise ValueError(f"Unsupported entry: {item}")
        if (item.is_file() and item.name == ".DS_Store"
                or item.is_dir() and item.name == "__pycache__"
                or item.is_file() and item.parent.name == "__pycache__" and item.suffix == ".pyc"):
            continue
        if installed and relative == MARKER:
            continue
        manifest[relative] = hashlib.sha256(item.read_bytes()).hexdigest() if item.is_file() else None
    return hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()


def load_skills():
    catalog = json.loads((REPO / "skills.json").read_text(encoding="utf-8"))
    for name, entry in catalog.items():
        targets = entry["targets"] if isinstance(entry, dict) else entry
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name):
            raise ValueError(f"Invalid skill name: {name}")
        if not isinstance(targets, list) or not targets or not set(targets) <= set(TARGETS):
            raise ValueError(f"Invalid targets for {name}: {targets}")
        source = REPO / (entry["source"] if isinstance(entry, dict) else f"skills/{name}")
        if not source.resolve().is_relative_to(REPO) or source.name != name:
            raise ValueError(f"Invalid skill source: {source}")
        if source.parent.is_symlink() or source.is_symlink() or not (source / "SKILL.md").is_file():
            raise ValueError(f"Missing or invalid skill: {source}")
        marker = source / MARKER
        if marker.exists() or marker.is_symlink():
            raise ValueError(f"Reserved file in source: {marker}")
        yield name, targets, source, digest(source)


def skill_state(destination, expected):
    if destination.is_symlink() or (destination.exists() and not destination.is_dir()):
        return "conflict"
    if not destination.exists():
        return "missing"
    marker = destination / MARKER
    if marker.is_symlink() or (marker.exists() and not marker.is_file()):
        return "conflict"
    try:
        current = digest(destination, installed=True)
    except ValueError:
        return "conflict"
    if not marker.exists():
        if current == expected or current in LEGACY_SKILLS.get(destination.name, ()):
            return "outdated"
        return "conflict"
    saved = marker.read_text(encoding="utf-8").strip()
    if saved != current:
        return "conflict"
    return "current" if current == expected else "outdated"


@contextmanager
def lock(root):
    # ponytail: one lock per client; split by skill if simultaneous installs become necessary.
    root.mkdir(parents=True, exist_ok=True)
    directory = root / ".team-config-sync.lock"
    try:
        directory.mkdir()
    except FileExistsError as error:
        raise ValueError(f"Sync already running or interrupted. Check lock: {directory}") from error
    try:
        yield
    finally:
        directory.rmdir()


def install(source, destination, expected, state):
    # Stage beside the skill root so renames stay on the same filesystem.
    previous = destination.parent.parent / f".team-config-backup-{destination.name}"
    if previous.exists() or previous.is_symlink():
        raise ValueError(f"Previous sync left a backup: {previous}")
    with TemporaryDirectory(prefix=".team-config-", dir=destination.parent.parent) as temporary:
        staged = Path(temporary) / "new"
        shutil.copytree(source, staged, symlinks=True, ignore=shutil.ignore_patterns("__pycache__", ".DS_Store"))
        if digest(staged) != expected:
            raise ValueError(f"Source changed during sync: {source}")
        (staged / MARKER).write_text(expected + "\n", encoding="utf-8")
        if skill_state(destination, expected) != state:
            raise ValueError(f"Destination changed during sync: {destination}")
        if state == "outdated":
            destination.rename(previous)
        try:
            staged.rename(destination)
        except BaseException:
            if previous.exists():
                previous.rename(destination)
            raise
        if previous.exists():
            shutil.rmtree(previous)


def report(catalog, target, root, sync):
    print(f"[{target}] {root}")
    selected = {name for name, targets, _, _ in catalog if target in targets}
    success = True
    for name, targets, source, expected in catalog:
        if target not in targets:
            continue
        destination = root / name
        state = skill_state(destination, expected)
        if sync and state in ("missing", "outdated"):
            install(source, destination, expected, state)
            state = "installed" if state == "missing" else "updated"
        print(f"  {state}: {name}")
        success &= state in ("current", "installed", "updated")
    if root.is_dir():
        for item in sorted(root.iterdir()):
            if item.name not in selected and not item.is_symlink() and (item / MARKER).is_file():
                print(f"  retired (kept): {item.name}")
    return success


def report_target(catalog, target, sync, *, terminal=True):
    config = config_root(target)
    root = skill_root(target).resolve()
    terminal_ready = True
    if terminal and target == "codex" and sys.platform == "darwin" and shutil.which("codex"):
        terminal_ready = install_shell_hook(sync, "Terminal.app", TERMINAL_SHELL_HOOK)
    if not sync:
        return terminal_ready & report(catalog, target, root, sync=False) & activation(target, config, sync=False) & package_rules(target, config, sync=False)
    with lock(root):
        return terminal_ready & report(catalog, target, root, sync=True) & activation(target, config, sync=True) & package_rules(target, config, sync=True)


def find_managed_span(document, begin, end):
    if begin not in document and end not in document:
        return None
    if document.count(begin) != 1 or document.count(end) != 1:
        return "conflict"
    start = document.index(begin)
    end_start = document.index(end)
    if start > end_start:
        return "conflict"
    begin_stop = start + len(begin)
    stop = end_start + len(end)
    before_begin_ok = start == 0 or document[start - 1:start] == b"\n"
    after_begin_ok = document[begin_stop:begin_stop + 1] == b"\n" or document[begin_stop:begin_stop + 2] == b"\r\n"
    before_end_ok = end_start > 0 and document[end_start - 1:end_start] == b"\n"
    after_end_ok = stop == len(document) or document[stop:stop + 1] == b"\n" or document[stop:stop + 2] == b"\r\n"
    if not (before_begin_ok and after_begin_ok and before_end_ok and after_end_ok):
        return "conflict"
    return start, stop


def activation_spec(target, config):
    if target == "codex":
        override = config / "AGENTS.override.md"
        path = override if override.exists() or override.is_symlink() else config / "AGENTS.md"
        block = f"{RULE_BEGIN}\n## 团队模型协作\n\n{RULE}\n{RULE_END}"
        legacy = (f"{RULE_BEGIN}\n## Codex 与 Gemini 协作\n\n{LEGACY_RULE}\n{RULE_END}",)
    elif target == "claude":
        path = config / "CLAUDE.md"
        claude_block = (f"{RULE_BEGIN}\n## 团队模型协作\n\n{RULE}\n"
                        "Claude 主控任务同时读取 `claude-team-workflow` Skill。\n")
        previous_fallback = (
            "已登录浏览器任务本端无法执行时，可派一次 Codex CLI 实查。CLI 已回报没有获授权的浏览器工具、"
            "Chrome 访问被拒或当前会话无法完成审批时，立即用同项目的 `team_codex_desktop` 接续受阻步骤，"
            "在本轮收齐桌面回执后再交付。CLI 已有可核实页面证据时直接采用。\n"
        )
        recent_fallback = (
            "已登录浏览器任务本端无法执行时，停止重复查找本端浏览器工具。Codex CLI 可用或可用性待验证时，"
            "先用已核验的项目入口派一次 CLI 并读正文。cmux 的 `team_cmux.list_sessions` 成功即核验了入口，空列表只表示没有已有派单。"
            "CLI 有可核实页面证据时直接采用；CLI 缺浏览器、Chrome 访问被拒或无法申请审批时，"
            "立即用同项目的 `team_codex_desktop` 接续受阻步骤，本轮收齐桌面回执后再交付。\n"
        )
        route = (
            "跨端派单前按 `team-workflow` 读取当前真实工作区的协作记录，以用户本次确认的实际接单端为先。"
            "选择 Codex 桌面时直接用 `team_codex_desktop`；选择 Antigravity 桌面时用 `team_gemini_desktop`。"
            "仅在 Codex CLI 已获授权时使用 CLI；CLI 确认受阻再核对另一个已授权入口并收回执。\n"
        )
        block = f"{claude_block}{route}{RULE_END}"
        legacy = tuple(f"{claude_block}{item}{RULE_END}" for item in (previous_fallback, recent_fallback)) + tuple(
            f"{claude_block.replace(RULE, old_rule)}{RULE_END}"
            for old_rule in (RULE, PREVIOUS_RULE, LEGACY_RULE)
        )
    else:
        path = config / "rules/team-workflow.md"
        block = f"{RULE_BEGIN}\n{RULE}\n{RULE_END}"
        legacy = (f"{RULE_BEGIN}\n{LEGACY_RULE}\n{RULE_END}",)
    if target != "claude":
        legacy += (block.replace(RULE, PREVIOUS_RULE),)
    return path, block.encode("utf-8"), tuple(item.encode("utf-8") for item in legacy)


def activation(target, config, sync):
    path, block, legacy = activation_spec(target, config)
    if path.is_symlink() or (path.exists() and not path.is_file()):
        print(f"  conflict: activation {path}")
        return False
    original = path.read_bytes() if path.is_file() else None
    document = original or b""
    if target == "antigravity" and original is not None:
        if not any(document.startswith(prefix) for prefix in ANTIGRAVITY_FRONTMATTERS):
            print(f"  conflict: activation {path}")
            return False
    span = find_managed_span(document, RULE_BEGIN.encode("utf-8"), RULE_END.encode("utf-8"))
    if span == "conflict":
        print(f"  conflict: activation {path}")
        return False
    if span is None:
        if target == "antigravity" and original is not None:
            print(f"  conflict: activation {path}")
            return False
        if target == "antigravity":
            updated = (ANTIGRAVITY_FRONTMATTER + "\n").encode("utf-8") + block + b"\n"
        else:
            separator = b"" if not document else b"\n" if document.endswith(b"\n") else b"\n\n"
            updated = document + separator + block + b"\n"
        state = "missing"
    else:
        start, stop = span
        current = document[start:stop]
        normalized = current.replace(b"\r\n", b"\n")
        if normalized == block:
            print(f"  current: activation {path}")
            return True
        if normalized not in legacy:
            print(f"  conflict: activation {path}")
            return False
        replacement = block.replace(b"\n", b"\r\n") if b"\r\n" in current else block
        state, updated = "outdated", document[:start] + replacement + document[stop:]

    if not sync:
        print(f"  {state}: activation {path}")
        return False
    desktop_setup.write_bytes(path, original, updated)
    print(f"  {'installed' if state == 'missing' else 'updated'}: activation {path}")
    return True


def package_rules(target, config, sync):
    if target == "claude":
        return True
    if target == "codex":
        override = config / "AGENTS.override.md"
        path = override if override.exists() or override.is_symlink() else config / "AGENTS.md"
        rules = [(REPO / "packages/codex/rules/codex-AGENTS.snippet.md", path)]
    else:
        rules = [
            (REPO / "packages/gemini/rules/gemini-codex-workflow.md", config / "rules/gemini-codex-workflow.md"),
            (REPO / "packages/codex/rules/gemini-helper.snippet.md", config / "rules/gemini-helper.md"),
        ]

    history_path = config / ".team-config-rules.json"
    original_history, history = desktop_setup.read_object(history_path)
    success = True
    for source, path in rules:
        content = source.read_bytes().strip()
        if not content:
            raise ValueError(f"Empty workflow rule: {source}")
        if source.name == "gemini-helper.snippet.md" and not content.startswith(b"---"):
            content = b"---\ntrigger: always_on\n---\n\n" + content
        if path.is_symlink() or (path.exists() and not path.is_file()):
            print(f"  conflict: rule {path}")
            success = False
            continue
        original = path.read_bytes() if path.is_file() else None
        document = original or b""
        current = document.strip()
        if target == "codex":
            begin, end = b"<!-- codex-gemini-workflow:begin -->", b"<!-- codex-gemini-workflow:end -->"
            if not content.startswith(begin) or not content.endswith(end):
                raise ValueError(f"Invalid workflow rule markers: {source}")
            if begin in document or end in document:
                if document.count(begin) != 1 or document.count(end) != 1 or document.index(begin) > document.index(end):
                    print(f"  conflict: rule {path}")
                    success = False
                    continue
                start, stop = document.index(begin), document.index(end) + len(end)
                current = document[start:stop]
                updated = document[:start] + content + document[stop:]
            else:
                current = b""
                separator = b"" if not document else b"\n" if document.endswith(b"\n") else b"\n\n"
                updated = document + separator + content + b"\n"
        else:
            updated = content + b"\n"

        key = path.relative_to(config).as_posix()
        if current == content:
            state = "current"
        elif not current:
            state = "missing"
        elif hashlib.sha256(current).hexdigest() in (history.get(key), *LEGACY_RULES.get(source.name, ())):
            state = "outdated"
        else:
            state = "conflict"
        if sync and state in ("missing", "outdated"):
            desktop_setup.write_bytes(path, original, updated)
            state = "installed" if state == "missing" else "updated"
        print(f"  {state}: rule {path}")
        if state in ("current", "installed", "updated"):
            history[key] = hashlib.sha256(content).hexdigest()
        else:
            success = False
    if sync and history and (original_history is None or history != json.loads(original_history)):
        desktop_setup.write_object(history_path, original_history, history)
    return success


def client_command(executable, *args):
    result = subprocess.run(
        [executable, *args], cwd=REPO, text=True, capture_output=True, timeout=20
    )
    if result.returncode:
        raise ValueError(f"{Path(executable).name} {' '.join(args[:2])} failed (exit {result.returncode}).")
    return result.stdout


def claude_mcp_config():
    directory = claude_config_dir() if os.environ.get("CLAUDE_CONFIG_DIR") else Path.home()
    return directory / ".claude.json"


def cmux_registration(name, executable):
    if name == "codex":
        if not config_root("codex").exists():
            return None
        servers = json.loads(client_command(executable, "mcp", "list", "--json"))
        if not isinstance(servers, list) or any(not isinstance(server, dict) for server in servers):
            raise ValueError("Unexpected result from codex mcp list.")
        return next((server for server in servers if server.get("name") == CMUX_SERVER), None)
    if name == "claude":
        config = claude_mcp_config()
        _, document = desktop_setup.read_object(config)
    else:
        config = Path.home() / ".gemini/config/mcp_config.json"
        try:
            document = json.loads(config.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
    if not isinstance(document, dict) or not isinstance(document.get("mcpServers", {}), dict):
        raise ValueError(f"Expected an MCP server map in {config}.")
    return document.get("mcpServers", {}).get(CMUX_SERVER)


def registration_state(name, entry, command):
    if entry is None:
        return "missing"
    if not isinstance(entry, dict):
        return "conflict"
    if name == "codex":
        enabled = entry.get("enabled", True)
        entry = entry.get("transport", {})
    else:
        enabled = not entry.get("disabled", False)
    if name == "claude" and entry.get("type", "stdio") != "stdio":
        return "conflict"
    if (isinstance(entry, dict) and enabled and isinstance(entry.get("args"), list)
            and [entry.get("command"), *entry["args"]] == command):
        return "current"
    return "conflict"


def cmux_shell_hook(sync):
    return install_shell_hook(sync, "cmux", CMUX_SHELL_HOOK)


def install_shell_hook(sync, name, hook):
    begin, *_, end = hook.splitlines()
    home = Path.home()
    shell = Path(os.environ.get("SHELL") or "zsh").name
    if shell == "zsh":
        files = (Path(os.environ.get("ZDOTDIR") or home).expanduser() / ".zshrc",)
    elif shell == "bash":
        login_files = tuple(home / name for name in (".bash_profile", ".bash_login", ".profile"))
        files = (home / ".bashrc", next((item for item in login_files if item.exists()), login_files[0]))
    else:
        print(f"  skipped: {name} shell integration for {shell}")
        return True
    ready = True
    for path in files:
        if path.is_symlink() or (path.exists() and not path.is_file()):
            print(f"  conflict: {name} shell integration {path}")
            ready = False
            continue
        original = path.read_bytes() if path.is_file() else None
        document = original.decode("utf-8") if original is not None else ""
        if hook in document and document.count(begin) == document.count(end) == 1:
            print(f"  current: {name} shell integration {path}")
            continue
        if begin in document or end in document:
            print(f"  conflict: {name} shell integration {path}")
            ready = False
        elif sync:
            separator = "" if not document or document.endswith("\n") else "\n"
            updated = (document + separator + hook + "\n").encode()
            desktop_setup.write_bytes(path, original, updated)
            print(f"  installed: {name} shell integration {path}")
        else:
            print(f"  missing: {name} shell integration {path}")
            ready = False
    return ready


def report_cmux(catalog, sync, selection=None):
    # The launcher source is shipped in Git. The MCP points to a stable user path.
    if sys.platform != "darwin":
        raise ValueError("The cmux target requires macOS and the cmux desktop application.")
    binaries = cmux_binaries(mac_applications())
    participants = available_cli(binaries)
    if selection is not None:
        expected_cli = [name for name, harness in collaboration.CLI_HARNESSES.items()
                        if harness in selection["harnesses"]]
        missing = [name for name in expected_cli if not binaries[name]]
        if missing:
            raise ValueError("未检测到已选 CLI：" + ", ".join(missing))
        participants = expected_cli
    for name, executable in binaries.items():
        print(f"  {name}: {executable or 'missing'}")
    if not binaries["cmux"] or len(participants) < 2:
        raise ValueError("cmux collaboration requires cmux and at least two of codex, agy and claude.")

    tools = Path.home() / ".local" / "share" / "codex-gemini-config"
    destination = tools / "cmux"
    python = str(Path(shutil.which("python3") or sys.executable).absolute())
    command = [python, str(destination / "manager.py"), "mcp"]
    with TemporaryDirectory(prefix="team-cmux-source-") as temporary:
        source = Path(temporary)
        for filename in CMUX_FILES:
            item = REPO / "cmux" / filename
            if item.is_symlink() or not item.is_file():
                raise ValueError(f"Missing or invalid cmux bundle file: {item}")
            if filename in CMUX_LAUNCHERS and not os.access(item, os.X_OK):
                raise ValueError(f"The cmux launcher must be executable: {item}")
            shutil.copy2(item, source / filename)
        expected = digest(source)

        def configure():
            states = {name: registration_state(name, cmux_registration(name, binaries[name]), command)
                      for name in participants}
            for name, state in states.items():
                print(f"  {state}: {name} MCP {CMUX_SERVER}")
            state = skill_state(destination, expected)
            if state in ("current", "outdated") and any(
                not os.access(destination / name, os.X_OK) for name in CMUX_LAUNCHERS
            ):
                state = "conflict"
            print(f"  {state}: cmux bundle {destination}")
            skill_results = [report_target(catalog, CLI_TARGETS[name], sync, terminal=selection is None)
                             for name in participants]
            if sync and (state == "conflict" or "conflict" in states.values()):
                raise ValueError("Existing team_cmux files or MCP configuration differ or are disabled. Review the reported entry before retrying.")
            if not sync:
                shell_ready = cmux_shell_hook(sync=False)
                return all(skill_results) and state == "current" and all(s == "current" for s in states.values()) and shell_ready
            if state in ("missing", "outdated"):
                install(source, destination, expected, state)
                print(f"  {'installed' if state == 'missing' else 'updated'}: cmux bundle")
            for name, state in states.items():
                if state == "missing":
                    options = ("--scope", "user", "--transport", "stdio") if name == "claude" else ()
                    separator = () if name == "agy" else ("--",)
                    client_command(binaries[name], "mcp", "add", *options, CMUX_SERVER, *separator, *command)
                    entry = cmux_registration(name, binaries[name])
                    if registration_state(name, entry, command) != "current":
                        raise ValueError(f"Could not confirm the {CMUX_SERVER} registration for {name}.")
                    print(f"  current: {name} MCP {CMUX_SERVER}")
            print("  launchers: " + ", ".join(str(destination / f"{name}-cmux") for name in participants))
            return cmux_shell_hook(sync=True) and all(skill_results)

        if sync:
            with lock(tools):
                return configure()
        return configure()


def report_desktop(catalog, sync, selection=None):
    apps = mac_applications()
    binaries = cmux_binaries(apps)
    harnesses = selection["harnesses"] if selection is not None else (
        "codex-desktop", "antigravity-desktop", *(("claude-cli",) if binaries["claude"] else ())
    )
    codex_desktop = "codex-desktop" in harnesses
    gemini_desktop = "antigravity-desktop" in harnesses
    claude_selected = "claude-cli" in harnesses
    desktops = tuple(name for name in DESKTOP_TARGETS if f"{name}-desktop" in harnesses)
    codex_to_gemini = gemini_desktop and (codex_desktop or "codex-cli" in harnesses)
    gemini_to_codex = codex_desktop and (gemini_desktop or "agy" in harnesses)
    dependencies, problem = desktop_dependencies(apps, binaries, desktops, forward_for_codex=codex_to_gemini)
    if not dependencies:
        raise ValueError(problem)
    codex, node = dependencies
    python = str(Path(sys.executable).absolute())
    home = Path.home()
    tools = home / ".local/share/codex-gemini-config"
    destination = tools / "desktop"
    print(f"[desktop] {destination}")

    with TemporaryDirectory(prefix="team-desktop-source-") as temporary:
        source = Path(temporary) / "bundle"
        shutil.copytree(REPO / "desktop/bundle", source, symlinks=True,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))
        for relative in ("codex-to-gemini/server.py", "codex-to-gemini/bridge.py",
                         "gemini-to-codex/server.mjs"):
            if not (source / relative).is_file():
                raise ValueError(f"Missing desktop bridge file: {relative}")
        expected = digest(source)

        def configure():
            state = skill_state(destination, expected)
            print(f"  {state}: desktop bundle {destination}")
            if sync and state == "conflict":
                raise ValueError("Existing desktop bundle differs. Its files have been preserved.")
            if sync and state in ("missing", "outdated"):
                install(source, destination, expected, state)
                print(f"  {'installed' if state == 'missing' else 'updated'}: desktop bundle")
            checks = [report_target(catalog, target, sync, terminal=selection is None) for target in desktops]
            if gemini_desktop:
                sidecar_ready = desktop_setup.configure_sidecar(destination, python, home, sync)
                checks.append(sidecar_ready)
            codex_home = config_root("codex")
            if codex_to_gemini:
                checks.append(desktop_setup.configure_forward(
                    destination, python, codex, codex_home, sync and sidecar_ready, client_command
                ))
            if gemini_to_codex:
                checks.append(desktop_setup.configure_reverse(
                    destination, node, home / ".gemini/config/mcp_config.json", codex_home, sync, client="Antigravity"
                ))
            if claude_selected and not binaries["claude"]:
                print("  missing: 已选 Claude Code CLI")
                checks.append(False)
            elif claude_selected:
                if codex_desktop:
                    checks.append(desktop_setup.configure_reverse(
                        destination, node, claude_mcp_config(), codex_home, sync, client="Claude"
                    ))
                if gemini_desktop and selection is not None:
                    checks.append(desktop_setup.configure_claude_forward(
                        destination, python, claude_mcp_config(), sync and sidecar_ready
                    ))
            return (sync or state == "current") and all(checks)

        if sync:
            with lock(tools):
                return configure()
        return configure()


def installation_targets(target, selection):
    if selection is None:
        if target == "auto":
            apps = mac_applications()
            return automatic_targets(apps, cmux_binaries(apps))
        return (target,)
    harnesses = selection["harnesses"]
    families = tuple(collaboration.HARNESSES[name] for name in harnesses)
    enabled = selection["collaboration"] == "enabled"
    if target in TARGETS:
        if target not in families:
            raise ValueError(f"安装范围 {target} 不在本次确认的入口中。")
        return (target,)
    if not enabled:
        return families
    desktop = len(families) >= 2 and any(name.endswith("-desktop") for name in harnesses)
    cmux = selection["cli_host"] == "cmux" and len(set(harnesses) & set(collaboration.CLI_HARNESSES.values())) >= 2
    if target == "desktop":
        if not desktop:
            raise ValueError("本次选择需要一个桌面端和另一个可与之协作的端。")
        return ("desktop", *families)
    if target == "cmux":
        if not cmux:
            raise ValueError("本次选择需要 cmux 和至少两个 CLI 入口。")
        return ("cmux",)
    return (*(("desktop",) if desktop else ()), *(("cmux",) if cmux else ()), *families)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("detect", "status", "init", "sync", "update"))
    parser.add_argument("--target", metavar="{" + ",".join(INSTALL_TARGETS) + "}")
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--harness", action="append", choices=tuple(collaboration.HARNESSES))
    parser.add_argument("--collaboration", choices=("enabled", "disabled"))
    parser.add_argument("--cli-host", choices=collaboration.HOSTS)
    args = parser.parse_args()
    if args.command == "detect":
        if args.target is not None:
            parser.error("detect checks every entry and does not take --target.")
    elif args.command == "init" and args.target is not None:
        parser.error("init records harnesses. Supply --harness instead of --target.")
    elif args.command != "init" and args.target is None:
        parser.error(f"{args.command} requires --target.")
    if args.target == "gemini-cli":
        parser.error("gemini-cli is retired. For the Antigravity app or agy, use --target antigravity.")
    if args.target is not None and args.target not in INSTALL_TARGETS:
        parser.error(f"unknown target {args.target!r}. Choose from {', '.join(INSTALL_TARGETS)}.")
    try:
        workspace = args.workspace.expanduser().resolve(strict=True)
        if not workspace.is_dir():
            raise ValueError(f"不是工作区目录：{workspace}")
        if args.command in ("detect", "status"):
            selection = collaboration.current(workspace)
            label = json.dumps(selection, ensure_ascii=False) if selection else "待初始化"
            print(f"当前工作区协作配置 {workspace}：{label}")
            if args.command == "detect":
                detect()
                return 0
        else:
            if sys.stdin.isatty() and not (args.harness and args.collaboration) and args.command != "init":
                detect()
            selection = collaboration.choose(args, workspace)
            detected = detected_harnesses()
            selection["detection"] = {
                name: "detected" if detected[name] else "not_detected"
                for name in selection["harnesses"]
            }
            if args.command == "init":
                with lock(collaboration.config_path().parent):
                    collaboration.save(workspace, selection, "recorded")
                return 0
        if args.command == "status" and args.target in TARGETS:
            targets = (args.target,)
        else:
            targets = installation_targets(args.target, selection)
        if args.command in ("sync", "update"):
            print("本次确认的入口 " + ", ".join(selection["harnesses"]) +
                  f"（协作 {selection['collaboration']}），配置组件 " + ", ".join(targets), flush=True)
        if args.command == "update":
            subprocess.run(["git", "pull", "--ff-only"], cwd=REPO, check=True)
            command = [sys.executable, str(REPO / "sync.py"), "sync", "--target", args.target,
                       "--workspace", str(workspace), "--collaboration", selection["collaboration"]]
            for name in selection["harnesses"]:
                command.extend(("--harness", name))
            if selection["cli_host"]:
                command.extend(("--cli-host", selection["cli_host"]))
            return subprocess.run(command).returncode
        catalog = list(load_skills())
        sync = args.command == "sync"
        if args.target == "auto":
            if not targets:
                print("未检测到可配置的客户端。")
                return 0
            print("本次配置：" + ", ".join(targets), flush=True)
        success = True
        for target in targets:
            try:
                if target == "cmux":
                    success &= report_cmux(catalog, sync, selection)
                elif target == "desktop":
                    success &= report_desktop(catalog, sync, selection)
                else:
                    terminal = selection is None or (
                        selection["collaboration"] == "enabled" and selection["cli_host"] == "terminal"
                    )
                    success &= report_target(catalog, target, sync, terminal=terminal)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                print(f"[{target}] {error}", file=sys.stderr)
                success = False
        if sync:
            selection["applied_targets"] = list(targets)
            with lock(collaboration.config_path().parent):
                collaboration.save(workspace, selection, "configured" if success else "blocked")
        return 0 if success else 1
    except (OSError, ValueError, EOFError, subprocess.SubprocessError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
