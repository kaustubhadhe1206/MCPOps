"""
Slack MCP server.

Exposes tools for posting messages, threading replies, and tagging users.

This server is intentionally similar in shape to github_mcp — the point is
to show that once you've built one OAuth-protected MCP server, the second
one follows the same pattern. This is how MCP scales across an org.
"""
import os

import httpx
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("slack")

MODE = os.getenv("DEVOPS_BRAIN_MODE", "mock")
SLACK_API = "https://slack.com/api"
DEFAULT_CHANNEL = os.getenv("SLACK_CHANNEL", "#incidents")


def _get_token() -> str:
    token = os.getenv("SLACK_BOT_TOKEN")
    if not token and MODE != "mock":
        raise RuntimeError("SLACK_BOT_TOKEN not set and not in mock mode")
    return token or "mock-token"


def _auth_headers() -> dict:
    return {
        "Authorization": f"Bearer {_get_token()}",
        "Content-Type": "application/json; charset=utf-8",
    }


# ─────────────────────────────────────────────────────────────────────
# TOOLS
# ─────────────────────────────────────────────────────────────────────

@mcp.tool()
async def post_message(
    text: str,
    channel: str | None = None,
    thread_ts: str | None = None,
) -> dict:
    """
    Post a message to a Slack channel (or to a thread if thread_ts given).

    Returns the message timestamp (`ts`) — pass it back as thread_ts on
    follow-up calls to keep an incident thread cohesive.
    """
    channel = channel or DEFAULT_CHANNEL

    if MODE == "mock":
        return _mock_post(channel, text, thread_ts)

    payload = {"channel": channel, "text": text}
    if thread_ts:
        payload["thread_ts"] = thread_ts

    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{SLACK_API}/chat.postMessage",
            headers=_auth_headers(),
            json=payload,
            timeout=30,
        )
        data = resp.json()
        if not data.get("ok"):
            return {"success": False, "error": data.get("error")}
        return {
            "success": True,
            "channel": channel,
            "ts": data["ts"],
            "thread_ts": thread_ts or data["ts"],
        }


@mcp.tool()
async def page_oncall(
    severity: str,
    summary: str,
    channel: str | None = None,
) -> dict:
    """
    Page the on-call engineer with @here / @channel based on severity.
    Critical → @channel; warning → @here; info → no ping.
    """
    channel = channel or DEFAULT_CHANNEL

    mention = ""
    if severity == "critical":
        mention = "<!channel> "
    elif severity == "warning":
        mention = "<!here> "

    text = f"{mention}[{severity.upper()}] {summary}"
    return await post_message(text=text, channel=channel)


# ─────────────────────────────────────────────────────────────────────
# Mocks
# ─────────────────────────────────────────────────────────────────────

_mock_ts_counter = 1747700000


def _mock_post(channel: str, text: str, thread_ts: str | None) -> dict:
    global _mock_ts_counter
    _mock_ts_counter += 1
    ts = f"{_mock_ts_counter}.000100"
    label = f"thread {thread_ts}" if thread_ts else "new thread"
    print(f"\n[MOCK Slack] {channel} ({label}):")
    print(f"  {text}\n")
    return {
        "success": True,
        "channel": channel,
        "ts": ts,
        "thread_ts": thread_ts or ts,
    }


if __name__ == "__main__":
    mcp.run(transport="stdio")
