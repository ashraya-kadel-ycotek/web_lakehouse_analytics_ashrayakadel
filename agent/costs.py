"""What each question costs, in one CSV file with one row per question.

The prices are the list prices of Groq. On the free plan nothing is charged, so the file
shows what the questions would cost on the paid plan.
"""

import csv
import os
import threading
from datetime import UTC, datetime
from pathlib import Path

# US dollars for 1 million tokens: input, cached input, output. Read on 2 January 2027 at
# https://console.groq.com/docs/models. A new model needs a new line here.
PRICES = {
    "openai/gpt-oss-120b": (0.33, 0.17, 0.71),
    "qwen/qwen3.8-27b": (0.80, 0.80, 4.00),
}
FILE = Path(os.environ.get("AI_COSTS_FILE", Path(__file__).parent / "data" / "costs.csv"))
COLUMNS = (
    "time_utc",
    "chat",
    "question",
    "status",
    "models",
    "requests",
    "input_tokens",
    "cached_tokens",
    "output_tokens",
    "cost_usd",
    "total_cost_usd",
    "seconds",
)

_one_writer = threading.Lock()


def add_up(replies: list[tuple]) -> dict:
    """Add up the replies of the AI for one question. Each is a model with its tokens."""
    cost = 0.0
    for model, usage in replies:
        if model not in PRICES:
            cost = None  # Better no cost than a wrong one.
            break
        full, cached, output = PRICES[model]
        new = usage.input_tokens - usage.cache_read_tokens
        cost += new * full + usage.cache_read_tokens * cached + usage.output_tokens * output
    return {
        "models": " + ".join(dict.fromkeys(model for model, _ in replies)),
        "requests": len(replies),
        "input_tokens": sum(usage.input_tokens for _, usage in replies),
        "cached_tokens": sum(usage.cache_read_tokens for _, usage in replies),
        "output_tokens": sum(usage.output_tokens for _, usage in replies),
        "cost_usd": None if cost is None else round(cost / 1_000_000, 6),
    }


def write(question: str, chat_id: str, status: str, used: dict, seconds: float) -> float:
    """Add a row for this question. Return the cost of all questions so far."""
    # Excel would run a text that starts like this as a formula.
    text = f"'{question}" if question.startswith(("=", "+", "-", "@", "\t", "\r")) else question
    with _one_writer:
        total = round(_total() + (used["cost_usd"] or 0), 6)
        row = {"time_utc": datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S"), "chat": chat_id}
        row |= {"question": text, "status": status, "total_cost_usd": total, "seconds": seconds}
        FILE.parent.mkdir(parents=True, exist_ok=True)
        # utf-8-sig tells Excel that the file is UTF-8.
        with FILE.open("a", encoding="utf-8-sig", newline="") as file:
            writer = csv.DictWriter(file, COLUMNS)
            if file.tell() == 0:
                writer.writeheader()
            writer.writerow(row | used)
    return total


def _total() -> float:
    if not FILE.exists():
        return 0.0
    with FILE.open(encoding="utf-8-sig", newline="") as file:
        return sum(float(row["cost_usd"] or 0) for row in csv.DictReader(file))
