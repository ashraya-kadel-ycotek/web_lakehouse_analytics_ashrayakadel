"""The MCP server with the tools of the AI analyst.

The chat app starts it as its own program and hands over the passwords of the data. Only
this program has them, and the AI reaches the data only through its tools. Every call is
written to a log, one JSON line each.
"""

import json
import os
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mcp.server.mcpserver import MCPServer  # noqa: E402
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError  # noqa: E402

import tools  # noqa: E402
from gold import Refused  # noqa: E402

LOG_FILE = Path(os.environ.get("AI_LOG_FILE", ROOT / "agent" / "data" / "tool_calls.jsonl"))
_one_line = threading.Lock()


def write_log(line: dict) -> None:
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with _one_line, LOG_FILE.open("a", encoding="utf-8") as file:
        file.write(json.dumps(line, ensure_ascii=False) + "\n")


class LoggedServer(MCPServer):
    """Every call passes here, also one with a wrong form or an unknown tool."""

    async def call_tool(self, name, arguments, context=None):
        """Run the tool. Log the form, the SQL, the rows, the time, and any refusal."""
        if name == "read_result":  # Shows the page a result that is in the log already.
            return await super().call_tool(name, arguments, context)
        start = time.perf_counter()
        line = {"time": datetime.now(UTC).isoformat(timespec="seconds")}
        line |= {"tool": name, "form": arguments}
        try:
            answer = await super().call_tool(name, arguments, context)
            if name in ("query_metric", "run_readonly_sql"):
                line |= about_result(json.loads(answer.content[0].text)["result_id"])
            if name == "weekly_summary":
                ids = json.loads(answer.content[0].text)["result_ids"]
                line["results"] = [about_result(result_id) for result_id in ids]
            return answer
        except UnexpectedToolError as error:
            reason = error.__cause__
            if isinstance(reason, Refused):
                line["refused"] = str(reason)
                raise ToolError(str(reason)) from None
            # The AI only hears that the tool failed.
            line["error"] = f"{type(reason).__name__}: {reason}"
            raise
        except ToolError as error:
            line["refused"] = str(error)
            raise
        finally:
            write_log(line | {"milliseconds": round((time.perf_counter() - start) * 1000)})


def about_result(result_id: str) -> dict:
    """Return the number, the size and the SQL of a result."""
    result = tools.RESULTS[result_id]
    return {
        "result_id": result["result_id"],
        "rows": len(result["data"]),
        "sql": result["sql"],
    }


def read_result(result_id: str) -> dict:
    """For the chat page, not for the AI: a result with its exact numbers."""
    if result_id not in tools.RESULTS:
        raise Refused(f"There is no result {result_id}.")
    return tools.RESULTS[result_id]


server = LoggedServer("web-analytics", log_level="WARNING")
for tool in (
    tools.list_metrics,
    tools.describe_dataset,
    tools.query_metric,
    tools.run_readonly_sql,
    tools.explain_result,
    tools.weekly_summary,
    read_result,
):
    server.tool(structured_output=False)(tool)

if __name__ == "__main__":
    server.run()
