"""The AI analyst: one question in, steps and an answer out. Only this file talks to the AI model."""

import asyncio
import json
import os
import re
import time
from collections.abc import AsyncIterator, Callable
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path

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

import costs
import memory
import settings
from prompt import instructions

LIMITS = UsageLimits(request_limit=8, tool_calls_limit=10)
LONGEST_WAIT = 65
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
        self.agent = Agent(
            model or build_model(),
            instructions=instructions(),
            output_type=[str, ToolOutput(AskUser, name="ask_user", description=AskUser.__doc__)],
            # read_result is for the page only.
            toolsets=[self.server.filtered(lambda _, tool: tool.name != "read_result")],
            retries=2,
            model_settings={
                "temperature": 0.2,
                "max_tokens": 1500,
                "extra_body": {"reasoning_effort": "low"},
            },
        )
        self.agent.output_validator(check_numbers)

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
            async with self.agent.iter(prompt, usage_limits=LIMITS) as run:
                async for node in run:
                    self._follow(node, seen, tell)
                output = run.result.output
            if isinstance(output, AskUser):
                status = "asked back"
                end |= {"text": output.question, "choices": output.choices}
            else:
                end["text"] = output = output.translate(PLAIN)
                end["unproven"] = unproven(output, run.all_messages())
            end["results"] = [await self._read(result_id) for result_id in seen["results"]]
            memory.remember(
                chat_id, question, seen["forms"], " / ".join([end["text"], *end["choices"]])
            )
        except LimitReached as reason:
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

    def _follow(self, node, seen: dict, tell: Callable[[dict], None]) -> None:
        """Tell the page about each call of a tool and its answer."""
        if Agent.is_call_tools_node(node):
            reply = node.model_response
            seen["replies"].append((reply.model_name, reply.usage))
            for part in reply.parts:
                if isinstance(part, ToolCallPart) and part.tool_name != "ask_user":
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
                    if ok and (found := re.search(r'"result_id":\s*"(r\d+)"', text)):
                        seen["results"].append(found[1])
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


def check_numbers(ctx: RunContext, output: str | AskUser) -> str | AskUser:
    """Send an answer with an unknown number back once. After that, the page shows a warning."""
    if isinstance(output, str) and ctx.retry == 0 and (wrong := unproven(output, ctx.messages)):
        listed = ", ".join(f"{number:.15g}" for number in wrong)
        raise ModelRetry(
            f"No tool gave these numbers: {listed}. Copy numbers exactly, or leave them out."
        )
    return output


def write_log(question: str, chat_id: str, seen: dict, end: dict) -> None:
    line = {"time": datetime.now(UTC).isoformat(timespec="seconds"), "chat": chat_id}
    line |= {"question": question, "calls": list(seen["calls"].values())}
    line |= {key: value for key, value in end.items() if key not in ("type", "results")}
    line["results"] = seen["results"]
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LOG_FILE.open("a", encoding="utf-8") as file:
        file.write(json.dumps(line, ensure_ascii=False) + "\n")
