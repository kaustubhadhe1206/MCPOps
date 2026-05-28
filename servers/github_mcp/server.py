"""
GitHub MCP server.

Exposes tools for creating GitHub issues, comments, and PRs.

What this server demonstrates that the others don't:
  - OAuth 2.0 bearer-token auth pattern (required for remote MCP servers)
  - Real external API integration (httpx → api.github.com)
  - Structured error handling for HTTP failures

In production, the OAuth flow works like this:
  1. User connects this MCP server in Claude Desktop / their agent
  2. Agent client redirects user to github.com/login/oauth/authorize
  3. GitHub redirects back with a code
  4. Agent exchanges code for an access token, stores it
  5. Every subsequent MCP tool call includes the token via FastMCP's
     auth dependency injection

For local dev we skip the OAuth dance and read GITHUB_TOKEN from env.
"""
import os
from typing import Annotated

import httpx
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("github")

MODE = os.getenv("DEVOPS_BRAIN_MODE", "mock")
GITHUB_API = "https://api.github.com"
DEFAULT_REPO = os.getenv("GITHUB_REPO", "your-org/your-repo")


# ─────────────────────────────────────────────────────────────────────
# Auth helper — same pattern you'd plug into FastMCP's auth callback
# ─────────────────────────────────────────────────────────────────────

def _get_token() -> str:
    """
    Resolve the OAuth bearer token.

    In production with FastMCP's auth hooks, this would come from the
    request context — the MCP client sends the token in the JSON-RPC
    request, FastMCP validates it, and injects it here.

    For local dev: read from env.
    """
    token = os.getenv("GITHUB_TOKEN")
    if not token and MODE != "mock":
        raise RuntimeError("GITHUB_TOKEN not set and not in mock mode")
    return token or "mock-token"


def _auth_headers() -> dict:
    return {
        "Authorization": f"Bearer {_get_token()}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


# ─────────────────────────────────────────────────────────────────────
# TOOLS
# ─────────────────────────────────────────────────────────────────────

@mcp.tool()
async def create_issue(
    title: str,
    body: str,
    labels: list[str] | None = None,
    repo: str | None = None,
) -> dict:
    """
    Create a GitHub issue.

    Args:
        title: short, scannable headline ("Pool exhaustion on api-service")
        body: full markdown body — include alert info, logs, hypothesis
        labels: tags like ['incident', 'severity-critical']
        repo: 'owner/name' format; defaults to env GITHUB_REPO
    """
    repo = repo or DEFAULT_REPO
    labels = labels or []

    if MODE == "mock":
        return _mock_create_issue(repo, title, body, labels)

    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{GITHUB_API}/repos/{repo}/issues",
            headers=_auth_headers(),
            json={"title": title, "body": body, "labels": labels},
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json()
        return {
            "success": True,
            "issue_number": data["number"],
            "url": data["html_url"],
            "title": data["title"],
        }


@mcp.tool()
async def add_comment(
    issue_number: int,
    body: str,
    repo: str | None = None,
) -> dict:
    """Add a comment to an existing GitHub issue (used for status updates)."""
    repo = repo or DEFAULT_REPO

    if MODE == "mock":
        print(f"\n[MOCK GitHub] comment on issue #{issue_number}:\n{body}\n")
        return {"success": True, "issue_number": issue_number}

    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{GITHUB_API}/repos/{repo}/issues/{issue_number}/comments",
            headers=_auth_headers(),
            json={"body": body},
            timeout=30,
        )
        resp.raise_for_status()
        return {"success": True, "issue_number": issue_number}


@mcp.tool()
async def search_recent_deploys(
    repo: str | None = None,
    hours: int = 24,
) -> list[dict]:
    """
    Find recent deployments — useful for correlating incidents with code changes.
    Maps to GitHub Deployments API in real mode.
    """
    repo = repo or DEFAULT_REPO

    if MODE == "mock":
        return [
            {
                "sha": "a3f9c2d",
                "deployed_at": "2026-05-19T13:45:00Z",
                "author": "alice@example.com",
                "title": "feat(api): expand user feed query",
                "url": f"https://github.com/{repo}/commit/a3f9c2d",
            },
        ]

    async with httpx.AsyncClient() as client:
        resp = await client.get(
            f"{GITHUB_API}/repos/{repo}/deployments",
            headers=_auth_headers(),
            timeout=30,
        )
        return resp.json()


# ─────────────────────────────────────────────────────────────────────
# Mock helpers
# ─────────────────────────────────────────────────────────────────────

_mock_issue_counter = 1000


def _mock_create_issue(repo: str, title: str, body: str, labels: list[str]) -> dict:
    global _mock_issue_counter
    _mock_issue_counter += 1
    print(f"\n[MOCK GitHub] Issue created in {repo}")
    print(f"  #{_mock_issue_counter}: {title}")
    print(f"  Labels: {labels}")
    print(f"  Body preview: {body[:200]}...\n")
    return {
        "success": True,
        "issue_number": _mock_issue_counter,
        "url": f"https://github.com/{repo}/issues/{_mock_issue_counter}",
        "title": title,
    }


if __name__ == "__main__":
    mcp.run(transport="stdio")
