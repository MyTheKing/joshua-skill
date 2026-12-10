#!/usr/bin/env python3
"""Preview or install only the Codex workflow skill and its MCP source."""

import argparse
from hashlib import sha256
import os
from pathlib import Path
import shutil
import tempfile


SOURCE = Path(__file__).resolve().parent / "skills" / "codex-gemini-workflow"

PREVIOUS_HASHES = {'SKILL.md': ('6fa596fced0349b93792373ee6ae77e48347c091efef0e3f27a46db0515e4cca', '6a3ed983d2d8d019bea4a786ee429e0a0240b4a558fa8c5450bf7f995ecdae3e', '49ab965e7f65195aecda68ab5a80a7d6967478c143f0343d7b96d106a6ae6197'), 'references/constraints.md': ('69e9dce682302571430f1a9e415dd23d1785dae01db4a78d83f642ed35b0f0a0', 'cb462641bf65eb8839e931371fc61b1b5b352d4d0d9175eb50221d4a7e7f76d4', '891372dc8726a510148e891debe295eb9056e8230f6f4c98e4ab3d76fb34b29d'), 'references/design-handoff.md': ('490e16c33a736f2c2dd9a13296dc733ca11a9abcec0e17a701571fdc711fcf38', '411cd79b78113006d5b2e1f0a1c40312892011da76236d079c41e81c62576e35'), 'scripts/server.py': ('effd7435f6ebfeaa82aa2fd9fa5ab0760f7ed2fd8c887dca2eb002dd916d1b65',)}

V5_HASHES = {'SKILL.md': 'cf7b876efb72621ae3d6da93f348b546793918c5f85b57f95b22f923a68612b0', 'references/gemini-capabilities.md': 'b10e573feff8afcc9b5f3fbd769ba243b70a6cfbf2a082dad3c68b46cd3cc22e', 'references/design-handoff.md': 'fd3bbedf1820e02d6880b3fc52ba10676f6d29858e45764e640e014fdbb47e99', 'references/constraints.md': '3c8801e80ef094c92557cc4a89ef6d2f287dff294c0fefc0ad96e76a6288e5cf', 'scripts/server.py': '0a82cbebf52aa9546e9adb7dfb7f3207960e72b715c11cbde91768ffbe33eeff'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex-home", type=Path, default=Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex"))
    parser.add_argument("--apply", action="store_true", help="Copy the workflow skill. Default is a dry run.")
    args = parser.parse_args()
    skills = args.codex_home.expanduser() / "skills"
    target = skills / SOURCE.name
    try:
        if skills.is_symlink() or target.is_symlink():
            raise ValueError(f"Symbolic-link target: {target}")
        if target.exists():
            source_files = {path.relative_to(SOURCE): path for path in SOURCE.rglob("*") if path.is_file()}
            installed = {path.relative_to(target): path for path in target.rglob("*") if path.is_file()}
            added_references = {Path("references") / name for name in ("gemini-capabilities.md", "orca.md", "routing.md")}
            missing = source_files.keys() - installed.keys()
            if (installed.keys() - source_files.keys() or missing - added_references
                    or any(path.is_symlink() for path in target.rglob("*"))):
                raise ValueError(f"Existing installation differs. Preserve or move it before upgrading: {target}")
            changes = []
            for name, source in source_files.items():
                destination = target / name
                if name in missing:
                    if destination.exists():
                        raise ValueError(f"Capability reference path is already occupied: {destination}")
                    changes.append((source, destination))
                    continue
                original = destination.read_bytes()
                contents = source.read_bytes()
                if original != contents:
                    if sha256(original).hexdigest() not in (*PREVIOUS_HASHES.get(name.as_posix(), ()), V5_HASHES.get(name.as_posix())):
                        raise ValueError(f"Existing custom file differs. Merge it before upgrading: {destination}")
                    changes.append((source, destination))
            if not changes:
                print(f"Already installed: {target}")
                return
            print(f"{'Upgrade' if args.apply else 'Would upgrade'}: {target}")
            if args.apply:
                with tempfile.TemporaryDirectory(prefix=".codex-gemini-", dir=skills) as staging:
                    for index, (source, destination) in enumerate(changes):
                        staged = Path(staging) / str(index)
                        shutil.copy2(source, staged)
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        staged.replace(destination)
            return
        print(f"{'Install' if args.apply else 'Would install'}: {target}")
        if args.apply:
            skills.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix=".codex-gemini-", dir=skills) as staging:
                staged = Path(staging) / SOURCE.name
                shutil.copytree(SOURCE, staged)
                staged.rename(target)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
