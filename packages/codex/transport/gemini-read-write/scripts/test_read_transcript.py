import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from read_transcript import find_conversation, read_messages


def log_row(kind, source, content, **fields):
    return json.dumps(dict(
        type=kind, source=source, status="DONE", content=content, **fields
    )) + "\n"


rows = [
    log_row(
        "USER_INPUT",
        "USER_EXPLICIT",
        "<USER_REQUEST>\n第一条\n</USER_REQUEST>\n<ADDITIONAL_METADATA>\nprivate"
        "\n</ADDITIONAL_METADATA>\n<USER_SETTINGS_CHANGE>\nprivate\n</USER_SETTINGS_CHANGE>",
    ),
    log_row("PLANNER_RESPONSE", "MODEL", "internal", tool_calls=[{"name": "read"}]),
    log_row("SYSTEM_MESSAGE", "SYSTEM", "private"),
    log_row("PLANNER_RESPONSE", "MODEL", "回复", thinking="private", truncated_fields=["content"]),
    log_row("USER_INPUT", "USER_EXPLICIT", "", media=[{"path": "private"}]),
    '{"type": "PLANNER_RES',
]

result = read_messages(rows, limit=20)
assert [(item["role"], item["text"], item["truncated"]) for item in result["messages"]] == [
    ("user", "第一条", False),
    ("assistant", "回复", True),
    ("user", "", False),
]
assert result["partial_record"]
assert "private" not in json.dumps(result)
assert read_messages(rows, limit=1)["messages"] == result["messages"][-1:]
try:
    read_messages(["{invalid}\n", *rows], limit=20)
except ValueError:
    pass
else:
    raise AssertionError("Malformed complete records must fail")

with TemporaryDirectory() as directory:
    gemini = Path(directory)
    projects = gemini / "config" / "projects"
    projects.mkdir(parents=True)
    (projects / "project-a.json").write_text('{"id": "project-a", "name": "项目甲"}')
    (gemini / "antigravity").mkdir()
    first = "01234567-0123-4567-8123-456789abcdef"
    second = "01234567-0123-4567-8123-456789abcdea"
    with sqlite3.connect(gemini / "antigravity" / "conversation_summaries.db") as db:
        db.execute(
            """
            CREATE TABLE conversation_summaries(
                conversation_id, title, project_id, status, not_fully_idle,
                last_user_input_step_index, last_modified_time
            )
            """
        )
        db.executemany(
            "INSERT INTO conversation_summaries VALUES (?, '同名', ?, 'IDLE', 0, 3, 'time')",
            [(first, "project-a"), (second, "project-b")],
        )
    conversation_id, summary = find_conversation(gemini, "同名", "项目甲")
    assert str(conversation_id) == first
    assert summary["project_name"] == "项目甲"
    assert find_conversation(gemini, "同名", "project-a")[0] == conversation_id
    try:
        find_conversation(gemini, "同名")
    except ValueError as error:
        assert first in str(error) and second in str(error)
    else:
        raise AssertionError("Ambiguous titles must fail")
