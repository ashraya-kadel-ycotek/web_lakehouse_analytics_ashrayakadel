"""The web app of the AI analyst: one page, and one address that answers questions."""

import json
import os
import signal
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fastapi import FastAPI, HTTPException, Request  # noqa: E402
from fastapi.responses import FileResponse, StreamingResponse  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402
from starlette.middleware.trustedhost import TrustedHostMiddleware  # noqa: E402

from analyst import Analyst  # noqa: E402

PAGE = Path(__file__).with_name("page.html")


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    chat_id: UUID


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with Analyst() as app.state.analyst:
        yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
# Other websites in the same browser cannot reach the app under a name of their own.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])


@app.get("/")
def page() -> FileResponse:
    return FileResponse(PAGE, headers={"Cache-Control": "no-cache"})


@app.post("/api/ask")
async def ask(body: Question, request: Request) -> StreamingResponse:
    """Send each step as one line of JSON, as soon as it happens."""
    analyst = request.app.state.analyst
    if not await analyst.has_tools():
        # Stop, so that Docker starts the app again together with a new MCP server.
        os.kill(os.getpid(), signal.SIGTERM)
        raise HTTPException(503, "The tools have stopped.")
    events = analyst.ask(body.question, str(body.chat_id))

    async def lines():
        async for event in events:
            yield json.dumps(event, ensure_ascii=False) + "\n"

    return StreamingResponse(lines(), media_type="application/x-ndjson")
