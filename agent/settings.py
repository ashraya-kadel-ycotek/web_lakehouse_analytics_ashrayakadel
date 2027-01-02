"""Settings of the chat app. The passwords of the data go only to the MCP server."""

import os
import sys
from pathlib import Path

from mcp import StdioServerParameters

MODEL = os.environ.get("AI_MODEL", "openai/gpt-oss-120b")
BACKUP_MODEL = os.environ.get("AI_BACKUP_MODEL", "qwen/qwen3.8-27b")

# What the MCP server needs. Nothing else reaches it, also not the key of the AI model.
FOR_THE_SERVER = (
    "DUCKLAKE_BUCKET",
    "AI_READER_DB_PASSWORD",
    "AI_S3_ACCESS_KEY",
    "AI_S3_SECRET_KEY",
    "AI_DB_HOST",
    "AI_DB_PORT",
    "AI_S3_ENDPOINT",
    "AI_LOG_FILE",
)


def tool_server() -> StdioServerParameters:
    """Return how to start the MCP server. The app itself forgets the passwords."""
    return StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("server.py"))],
        env={name: os.environ.pop(name) for name in FOR_THE_SERVER if name in os.environ},
    )
