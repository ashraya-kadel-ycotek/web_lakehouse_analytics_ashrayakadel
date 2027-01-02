"""The AI analyst: one question in, steps and an answer out. Only this file talks to the AI model."""

import asyncio
import json
import os
import re
import time
from collections.abc import AsyncIterator, Callable
from contextvars import ContextVar
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Literal

from fastmcp.client.transports import StdioTransport
from groq import AsyncGroq
from pydantic import BaseModel, Field
from pydantic_ai import Agent, ModelRetry, RunContext, ToolOutput, UsageLimits
from pydantic_ai.exceptions import AgentRunError, FallbackExceptionGroup, ModelAPIError
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.groq import GroqModel
from pydantic_ai.models.wrapper import WrapperModel
from pydantic_ai.providers.groq import GroqProvider

import chart
import costs
import memory
import settings
from prompt import WRITER, instructions

LIMITS = UsageLimits(request_limit=8, tool_calls_limit=10)
LONGEST_WAIT = 65
# These end the work of the AI. They are not steps of their own.
OWN_TOOLS = ("ask_user", "create_chart", "weekly_summary")
# The model writes special spaces and hyphens, which look odd in some fonts.
PLAIN = {0x202F: " ", 0x00A0: " ", 0x2011: "-"}
LOG_FILE = Path(
    os.environ.get("AI_QUESTIONS_FILE", Path(__file__).parent / "data" / "questions.jsonl")
)

# Tells the page that we wait for Groq.
_on_wait: ContextVar[Callable[[float], None] | None] = ContextVar("on_wait", default=None)


class AskUser(BaseModel):
    """Ask back, when the question can mean different things."""

    question: str = Field(description="A short question to the user.")
    choices: list[str] = Field(
        min_length=2, max_length=3, description="Complete questions that the user can pick."
    )


class CreateChart(BaseModel):
    """Give the answer together with a chart of the last result. Call it instead of writing text."""

    answer: str = Field(description="The complete answer in words, as you would write it.")
    type: Literal["line", "bar"] = Field(description="line for time, bar for everything else.")
    x: str | None = Field(
        None, description="The column to split by, as in the rows. Leave it out for a single row."
    )
    y: list[str] = Field(
        min_length=1,
        max_length=6,
        description="Columns with numbers of one unit. For two periods: orders, orders_previous."
        " For changes only: orders_change.",
    )


class WeeklySummary(BaseModel):
    """Give the written summary of one week, the same numbers as on the page of the report."""

    week: date | None = Field(
        None, description="Any day of the week. Leave it out for the newest complete week."
    )


class LimitReached(AgentRunError):
    """The free limit of Groq is used up for longer than we want to wait."""


class PatientModel(WrapperModel):
    """Wait as long as Groq asks, when both models have reached their limit per minute."""

    async def request(self, *args, **options):
        for _ in range(4):
            try:
                return await super().request(*args, **options)
            except (FallbackExceptionGroup, ModelAPIError) as error:
                seconds = wait_for(error)
                if seconds is None:
                    raise
                if seconds > LONGEST_WAIT:
                    raise LimitReached(
                        f"The free limit of Groq is used up. Try again in {seconds / 60:.0f} minutes."
                    ) from None
                if tell := _on_wait.get():
                    tell(seconds)
                await asyncio.sleep(seconds + 0.5)
        raise LimitReached("Groq is too busy. Try again in a few minutes.")


def wait_for(error: Exception) -> float | None:
    """Return the shortest wait that Groq names, or None when waiting does not help."""
    errors = error.exceptions if isinstance(error, FallbackExceptionGroup) else [error]
    waits = [
        e.retry_after for e in errors if getattr(e, "status_code", None) == 429 and e.retry_after
    ]
    return min(waits) if waits else None


def groq(name: str) -> GroqModel:
    # No silent waiting inside the library: the other model is tried at once.
    client = AsyncGroq(api_key=os.environ["GROQ_API_KEY"], max_retries=0, timeout=60)
    return GroqModel(name, provider=GroqProvider(groq_client=client))


def build_model() -> PatientModel:
    return PatientModel(FallbackModel(groq(settings.MODEL), groq(settings.BACKUP_MODEL)))


def tool_server() -> MCPToolset:
    """Start the MCP server with the tools. It lives as long as the app."""
    program = settings.tool_server()
    transport = StdioTransport(program.command, program.args, env=program.env)
    return MCPToolset(transport, max_retries=3)


class Analyst:
    """Holds the AI and its tools. Use it with "async with"."""

    def __init__(self, model=None):
        self.server = tool_server()
        model = model or build_model()
        model_settings = {
            "temperature": 0,  # The same question should give the same answer.
            # On the free plan, the backup model refuses requests with a much higher limit.
            "max_tokens": 1500,
            "extra_body": {"reasoning_effort": "low"},
        }
        self.agent = Agent(
            model,
            instructions=instructions(),
            output_type=[
                str,
                ToolOutput(AskUser, name="ask_user", description=AskUser.__doc__),
                ToolOutput(CreateChart, name="create_chart", description=CreateChart.__doc__),
                ToolOutput(WeeklySummary, name="weekly_summary", description=WeeklySummary.__doc__),
            ],
            # Our code calls these two itself.
            toolsets=[
                self.server.filtered(
                    lambda _, tool: tool.name not in ("read_result", "weekly_summary")
                )
            ],
            retries=2,
            model_settings=model_settings,
        )
        self.agent.output_validator(self._check_chart)
        self.agent.output_validator(check_numbers)
        # Writes the weekly summary. It has no tools, only the numbers it is given.
        self.writer = Agent(
            model,
            instructions=WRITER,
            retries=2,
            model_settings=model_settings,
        )
        self.writer.output_validator(check_large_orders)
        self.writer.output_validator(check_numbers)

    async def __aenter__(self):
        await self.agent.__aenter__()
        return self

    async def __aexit__(self, *error):
        await self.agent.__aexit__(*error)

    async def has_tools(self) -> bool:
        """Return whether the MCP server still answers."""
        try:
            return bool(await asyncio.wait_for(self.server.client.list_tools(), 30))
        except Exception:
            return False

    async def ask(self, question: str, chat_id: str) -> AsyncIterator[dict]:
        """Answer a question. Yield each step as it happens, and the answer at the end."""
        events: asyncio.Queue[dict | None] = asyncio.Queue()
        work = asyncio.create_task(self._work(question, chat_id, events.put_nowait))
        work.add_done_callback(lambda _: events.put_nowait(None))
        try:
            while (event := await events.get()) is not None:
                yield event
            await work
        finally:
            work.cancel()

    async def _work(self, question: str, chat_id: str, tell: Callable[[dict], None]) -> None:
        _on_wait.set(lambda seconds: tell({"type": "waiting", "seconds": round(seconds)}))
        start = time.monotonic()
        seen = {"calls": {}, "forms": [], "results": [], "replies": []}
        end = {"type": "answer", "text": "", "choices": []}
        status = "answered"
        try:
            prompt = memory.as_text(memory.recall(chat_id)) + question
            output, messages = await self._run(self.agent, prompt, seen, tell)
            title = ""
            if isinstance(output, WeeklySummary):
                title, numbers = await self._collect(output, seen, tell)
                output, messages = await self._run(self.writer, numbers, seen, tell)
            if isinstance(output, AskUser):
                status = "asked back"
                end |= {"text": output.question, "choices": output.choices}
            else:
                text = words(output).translate(PLAIN)
                end |= {"text": title + text, "unproven": unproven(text, messages)}
            end["results"] = [await self._read(result_id) for result_id in seen["results"]]
            if isinstance(output, CreateChart):
                end["chart"] = self._draw(output, end["results"], seen, tell)
            memory.remember(
                chat_id, question, seen["forms"], " / ".join([end["text"], *end["choices"]])
            )
        except LimitReached as reason:
            status = "failed"
            end |= {"text": str(reason), "failed": True}
        except ModelRetry as reason:  # The weekly summary was refused, such as without data.
            status = "failed"
            end |= {"text": str(reason), "failed": True}
        except AgentRunError as error:
            status = "failed"
            end |= {"text": "I could not answer this. Please ask in another way.", "failed": True}
            end["error"] = f"{type(error).__name__}: {error}"[:500]
        except BaseException:  # Such as "New chat" in the middle. The tokens are used anyway.
            status = "stopped"
            raise
        finally:
            end["seconds"] = round(time.monotonic() - start, 1)
            used = costs.add_up(seen["replies"])
            total = costs.write(question, chat_id, status, used, end["seconds"])
            end |= used | {"total_cost_usd": total}
        write_log(question, chat_id, seen, end)
        end.pop("error", None)
        tell(end)

    async def _run(self, agent: Agent, prompt: str, seen: dict, tell) -> tuple:
        """Run one AI. Return what it says, and all messages."""
        async with agent.iter(prompt, usage_limits=LIMITS) as run:
            async for node in run:
                self._follow(node, seen, tell)
            return run.result.output, run.all_messages()

    async def _collect(self, asked: WeeklySummary, seen: dict, tell) -> tuple[str, str]:
        """Get the numbers of the week. Return the title, and the text for the writer."""
        form = asked.model_dump(mode="json", exclude_none=True)
        step = {"id": "weekly_summary", "tool": "weekly_summary"}
        seen["calls"][step["id"]] = form
        tell(step | {"type": "step", "form": form})
        try:
            numbers = await self.server.direct_call_tool("weekly_summary", form)
        except ModelRetry as reason:
            tell(step | {"type": "done", "ok": False, "text": str(reason)})
            raise
        numbers = numbers if isinstance(numbers, dict) else json.loads(numbers)
        seen["results"] += numbers.pop("result_ids")
        seen["forms"].append({"weekly_summary": numbers["week"]})
        text = json.dumps(numbers, ensure_ascii=False)
        tell(step | {"type": "done", "ok": True, "text": text})
        return f"**Weekly summary, {numbers['week']}**\n\n", text

    async def _check_chart(self, ctx: RunContext, output):
        """Send a chart that does not fit the result back once. After that, it is left out."""
        if isinstance(output, str) and ctx.retry == 0 and re.search(r'"y"\s*:\s*\[', output):
            raise ModelRetry("Do not write the chart as text. Call create_chart.")
        if isinstance(output, CreateChart) and ctx.retry == 0:
            returned = [p for m in ctx.messages for p in m.parts if isinstance(p, ToolReturnPart)]
            ids = [found for part in returned if (found := result_id_in(part))]
            if not ids:
                raise ModelRetry("There is no result yet. Use query_metric first.")
            try:
                chart.build(output.type, output.x, output.y, await self._read(ids[-1]))
            except chart.NoChart as reason:
                raise ModelRetry(str(reason)) from None
        return output

    def _draw(self, asked: CreateChart, results: list[dict], seen: dict, tell) -> dict | None:
        """Return the chart for the page, and show it as a step."""
        form = asked.model_dump(exclude={"answer"}, exclude_none=True)
        step = {"id": "create_chart", "tool": "create_chart"}
        seen["calls"][step["id"]] = form
        tell(step | {"type": "step", "form": form})
        try:
            if not results:
                raise chart.NoChart("There is no result to draw.")
            drawn = chart.build(asked.type, asked.x, asked.y, results[-1])
        except chart.NoChart as reason:
            tell(step | {"type": "done", "ok": False, "text": str(reason)})
            return None
        seen["forms"].append({"create_chart": form})
        tell(step | {"type": "done", "ok": True, "text": f"{len(drawn['points'])} points"})
        return drawn

    def _follow(self, node, seen: dict, tell: Callable[[dict], None]) -> None:
        """Tell the page about each call of a tool and its answer."""
        if Agent.is_call_tools_node(node):
            reply = node.model_response
            seen["replies"].append((reply.model_name, reply.usage))
            for part in reply.parts:
                if isinstance(part, ToolCallPart) and part.tool_name not in OWN_TOOLS:
                    form = part.args_as_dict(raise_if_invalid=False)
                    seen["calls"][part.tool_call_id] = form
                    tell(
                        {
                            "type": "step",
                            "id": part.tool_call_id,
                            "tool": part.tool_name,
                            "form": form,
                        }
                    )
        elif Agent.is_model_request_node(node):
            for part in node.request.parts:
                if isinstance(part, ToolReturnPart) and part.tool_call_id in seen["calls"]:
                    ok = part.outcome == "success"
                    text = part.model_response_str()
                    if ok and (result_id := result_id_in(part)):
                        seen["results"].append(result_id)
                        seen["forms"].append(seen["calls"][part.tool_call_id])
                    tell(
                        {
                            "type": "done",
                            "id": part.tool_call_id,
                            "ok": ok,
                            "text": text,
                        }
                    )

    async def _read(self, result_id: str) -> dict:
        answer = await self.server.direct_call_tool("read_result", {"result_id": result_id})
        return answer if isinstance(answer, dict) else json.loads(answer)


def result_id_in(part: ToolReturnPart) -> str | None:
    found = re.search(r'"result_id":\s*"(r\d+)"', part.model_response_str())
    return found[1] if found else None


def words(output) -> str:
    return output.answer if isinstance(output, CreateChart) else output


# No invented numbers --------------------------------------------------------


def numbers_in(text: str) -> set[float]:
    """Return the numbers of a text. Days and small counts are not checked."""
    found = {float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}
    return {n for n in found if not (n.is_integer() and n <= 31)}


def unproven(answer: str, messages: list[ModelMessage]) -> list[float]:
    """Return the numbers of the answer that no tool, question or instruction has named."""
    given = ""
    for message in messages:
        if isinstance(message, ModelRequest):
            given += f" {message.instructions} "
            # Our own request for a correction repeats the wrong number, so it proves nothing.
            sources = [p for p in message.parts if isinstance(p, ToolReturnPart | UserPromptPart)]
            given += " ".join(str(part.content) for part in sources)
    return sorted(numbers_in(answer) - numbers_in(given))


def check_numbers(ctx: RunContext, output):
    """Send an answer with an unknown number back once. After that, the page shows a warning."""
    text = words(output)
    if isinstance(text, str) and ctx.retry == 0 and (wrong := unproven(text, ctx.messages)):
        listed = ", ".join(f"{number:.15g}" for number in wrong)
        raise ModelRetry(
            f"No tool gave these numbers: {listed}. Copy numbers exactly, or leave them out."
        )
    return output


def check_large_orders(ctx: RunContext, output: str) -> str:
    """Send a summary back once, when it hides what very large orders did to the revenue."""
    change = re.search(r"large orders, the revenue changes by [+-]?([\d.]+%)", str(ctx.prompt))
    if change and ctx.retry == 0 and change[1] not in re.sub(r"\s", "", output):
        raise ModelRetry("Also say how the revenue changes without very large orders.")
    return output


def write_log(question: str, chat_id: str, seen: dict, end: dict) -> None:
    line = {"time": datetime.now(UTC).isoformat(timespec="seconds"), "chat": chat_id}
    line |= {"question": question, "calls": list(seen["calls"].values())}
    line |= {key: value for key, value in end.items() if key not in ("type", "results", "chart")}
    line["results"] = seen["results"]
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LOG_FILE.open("a", encoding="utf-8") as file:
        file.write(json.dumps(line, ensure_ascii=False) + "\n")
