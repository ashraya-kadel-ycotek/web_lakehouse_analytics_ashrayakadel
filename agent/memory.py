"""Remember the last three questions of each chat, in one JSON file."""

import json
import os
import threading
from pathlib import Path

KEEP_QUESTIONS = 3
KEEP_CHATS = 100
FILE = Path(os.environ.get("AI_CHATS_FILE", Path(__file__).parent / "data" / "chats.json"))

_one_writer = threading.Lock()


def recall(chat_id: str) -> list[dict]:
    """Return the last questions of a chat, with the filled-in forms and the answers."""
    return _read().get(chat_id, [])


def remember(chat_id: str, question: str, forms: list[dict], answer: str) -> None:
    """Add a question. Older ones than the last three are forgotten."""
    with _one_writer:
        chats = _read()
        turns = [*chats.pop(chat_id, []), {"question": question, "forms": forms, "answer": answer}]
        chats[chat_id] = turns[-KEEP_QUESTIONS:]
        newest = dict(list(chats.items())[-KEEP_CHATS:])
        FILE.parent.mkdir(parents=True, exist_ok=True)
        # Write next to the file first, so a crash never leaves half a file.
        draft = FILE.with_suffix(".draft")
        draft.write_text(json.dumps(newest, ensure_ascii=False, indent=1), encoding="utf-8")
        draft.replace(FILE)


def as_text(turns: list[dict]) -> str:
    """Write the last questions for the AI. Short: no rows and no SQL."""
    if not turns:
        return ""
    lines = ["Earlier in this chat, oldest first:"]
    for turn in turns:
        lines += [f"Question: {turn['question']}"]
        lines += [f"Form: {json.dumps(form, ensure_ascii=False)}" for form in turn["forms"]]
        lines += [f"Answer: {turn['answer']}"]
    return "\n".join(lines) + "\n\nNew question: "


def _read() -> dict:
    return json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
