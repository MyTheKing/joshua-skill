#!/usr/bin/env python3
"""Read the visible text from one Antigravity desktop or CLI conversation."""

import argparse
from collections import deque
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from uuid import UUID


def find_conversation(gemini_dir, title, project=None):
    projects = {}
    for path in (gemini_dir / "config" / "projects").glob("*.json"):
        try:
            entry = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(entry, dict) and entry.get("id") == path.stem:
            projects[path.stem] = entry.get("name")

    database = gemini_dir / "antigravity" / "conversation_summaries.db"
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT conversation_id, title, project_id, status, not_fully_idle,
                   last_user_input_step_index, last_modified_time
            FROM conversation_summaries WHERE title = ?
            """,
            (title,),
        ).fetchall()
    if project is not None:
        rows = [
            row for row in rows
            if project in (row["project_id"], projects.get(row["project_id"]))
        ]
    if not rows:
        raise ValueError("No matching title and project in the local Antigravity index")
    if len(rows) != 1:
        matches = ", ".join(
            f'{row["conversation_id"]} ({projects.get(row["project_id"]) or row["project_id"] or "no project"})'
            for row in rows
        )
        raise ValueError(f"Multiple matching conversations: {matches}")

    summary = dict(rows[0])
    summary.pop("conversation_id")
    summary["project_name"] = projects.get(summary["project_id"])
    return UUID(rows[0]["conversation_id"]), summary


def user_text(content):
    prefix = "<USER_REQUEST>\n"
    if content.startswith(prefix):
        request, boundary, _ = content[len(prefix):].rpartition(
            "\n</USER_REQUEST>\n<ADDITIONAL_METADATA>"
        )
        if boundary:
            return request
    return content


def read_messages(lines, limit):
    messages = deque(maxlen=limit)
    partial_record = False
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            step = json.loads(line)
        except json.JSONDecodeError:
            if not line.endswith("\n"):
                partial_record = True
                break
            raise ValueError(f"Invalid transcript record on line {number}") from None
        if not isinstance(step, dict):
            raise ValueError(f"Invalid transcript record on line {number}")
        if step.get("status") != "DONE":
            continue

        kind = (step.get("type"), step.get("source"))
        if kind == ("USER_INPUT", "USER_EXPLICIT"):
            role = "user"
        elif kind == ("PLANNER_RESPONSE", "MODEL") and not step.get("tool_calls"):
            role = "assistant"
        else:
            continue

        content = step.get("content")
        if not isinstance(content, str) or not content.strip():
            if role != "user" or not step.get("media"):
                continue
            content = ""
        if role == "user":
            content = user_text(content)
        messages.append({
            "role": role,
            "step": step.get("step_index"),
            "text": content,
            "truncated": "content" in (step.get("truncated_fields") or []),
        })
    return {"messages": list(messages), "partial_record": partial_record}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("conversation_id", type=UUID, nargs="?")
    target.add_argument("--title", help="Exact title in the local Antigravity index")
    parser.add_argument("--cli", action="store_true", help="Read an Antigravity CLI conversation by UUID")
    parser.add_argument("--project", help="Exact project name or ID (with --title)")
    parser.add_argument("--limit", type=int, default=20, help="Maximum number of messages")
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be a positive integer")
    if args.project is not None and args.title is None:
        parser.error("--project requires --title")
    if args.cli and args.title is not None:
        parser.error("--cli requires a conversation UUID")

    gemini_dir = Path.home() / ".gemini"
    conversation_id = args.conversation_id
    try:
        local_summary = None
        if args.title is not None:
            conversation_id, local_summary = find_conversation(gemini_dir, args.title, args.project)
        data_dir = "antigravity-cli" if args.cli else "antigravity"
        path = (
            gemini_dir / data_dir / "brain" / str(conversation_id)
            / ".system_generated" / "logs" / "transcript.jsonl"
        )
        with path.open(encoding="utf-8") as transcript:
            result = read_messages(transcript, args.limit)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    if local_summary is not None:
        result["local_summary"] = local_summary
    print(json.dumps({"conversation_id": str(conversation_id), **result}, ensure_ascii=False))


if __name__ == "__main__":
    main()
