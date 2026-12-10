#!/usr/bin/env python3
"""Read the visible text from one Antigravity desktop conversation."""

import argparse
from collections import deque
import json
from pathlib import Path
from uuid import UUID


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
    parser.add_argument("conversation_id", type=UUID)
    parser.add_argument("--limit", type=int, default=40, choices=range(1, 101), metavar="N")
    args = parser.parse_args()
    directory = Path.home() / ".gemini" / "antigravity" / "brain" / str(args.conversation_id)
    path = directory / ".system_generated" / "logs" / "transcript.jsonl"
    try:
        with path.open(encoding="utf-8") as transcript:
            result = read_messages(transcript, args.limit)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    print(json.dumps({"conversation_id": str(args.conversation_id), **result}, ensure_ascii=False))


if __name__ == "__main__":
    main()
