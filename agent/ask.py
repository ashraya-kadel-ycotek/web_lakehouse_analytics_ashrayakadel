"""Ask the analyst in the terminal. Questions of one call belong to one chat.

    uv run --no-project --env-file .env --with duckdb==1.5.2 --with pyyaml \\
        --with "pydantic-ai-slim[groq,mcp]==2.85.0" python agent/ask.py "How many orders last month?"
"""

import asyncio
import json
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from analyst import Analyst  # noqa: E402


async def main(questions: list[str]) -> None:
    chat_id = str(uuid.uuid4())
    async with Analyst() as analyst:
        for question in questions:
            print(f"\n> {question}")
            async for event in analyst.ask(question, chat_id):
                show(event)


def notes_of(event: dict) -> list[str]:
    """Return the notes of our code, each one once. They do not depend on the AI."""
    notes = [note for result in event.get("results", []) for note in result.get("notes", [])]
    return list(dict.fromkeys(notes))


def show(event: dict) -> None:
    match event["type"]:
        case "step":
            print(f"  {event['tool']} {json.dumps(event['form'], ensure_ascii=False)}")
        case "done" if not event["ok"]:
            print(f"  refused: {event['text'][:200]}")
        case "waiting":
            print(f"  waiting for Groq, {event['seconds']} seconds")
        case "answer":
            print(f"\n{event['text']}")
            for choice in event["choices"]:
                print(f"  [ ] {choice}")
            for note in notes_of(event):
                print(f"  NOTE: {note}")
            if event.get("unproven"):
                print(f"  WARNING: no tool gave {event['unproven']}")
            print(
                f"  ({event['models']}, {event['seconds']} s, {event['input_tokens']} tokens in,"
                f" {event['output_tokens']} out, ${event['cost_usd']} at list price)"
            )


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:] or ["How many orders did we have last month?"]))
