"""Tests of the web app with a pretended AI. They cost nothing, but need the containers.

Run from the repository root:
    uv run --no-project --env-file .env --with pytest --with httpx --with httpx2 \
        --with-requirements agent/requirements.txt pytest tests/test_agent_app.py
"""

import json
import uuid

import pytest
from fastapi.testclient import TestClient

from test_agent_analyst import ORDERS, analyst, own_files, script  # noqa: F401

import app  # noqa: E402


@pytest.fixture
def client(monkeypatch):
    model, _ = script(ORDERS, "There were 733 orders.")
    monkeypatch.setattr(app, "Analyst", lambda: analyst.Analyst(model))
    with TestClient(app.app, base_url="http://localhost") as client:
        yield client


def test_the_page_opens_only_under_its_own_name(client):
    assert "Ask the agent" in client.get("/").text
    assert client.get("/", headers={"Host": "other-site.example"}).status_code == 400


def test_a_question_gives_lines_with_steps_and_the_answer(client):
    body = {"question": "How many orders last month?", "chat_id": str(uuid.uuid4())}
    lines = client.post("/api/ask", json=body).text.splitlines()
    step, done, answer = map(json.loads, lines)
    assert step["tool"] == "query_metric" and json.loads(done["text"])["row_count"] == 1
    assert answer["results"][0]["rows"] == [{"orders": "733"}]


@pytest.mark.parametrize("wrong", [{"question": ""}, {"question": "x" * 1001}, {"chat_id": "abc"}])
def test_a_wrong_request_is_refused(client, wrong):
    body = {"question": "How many?", "chat_id": str(uuid.uuid4())} | wrong
    assert client.post("/api/ask", json=body).status_code == 422


def test_the_app_stops_when_its_tools_are_gone(client, monkeypatch):
    async def gone():
        return False

    stopped = []
    monkeypatch.setattr(app.app.state.analyst, "has_tools", gone)
    monkeypatch.setattr(app.os, "kill", lambda *signal: stopped.append(signal))
    body = {"question": "How many?", "chat_id": str(uuid.uuid4())}
    assert client.post("/api/ask", json=body).status_code == 503 and stopped
