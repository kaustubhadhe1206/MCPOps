# Claude Desktop integration

Once you've built these MCP servers, you can plug them straight into
Claude Desktop. This is the recruiter-friendly demo: open Claude Desktop,
type a question, and watch your custom servers handle it.

## Setup

Edit `~/Library/Application Support/Claude/claude_desktop_config.json`
(macOS) or the equivalent on your OS, and add:

```json
{
  "mcpServers": {
    "devops-metrics": {
      "command": "python",
      "args": ["-m", "servers.metrics_mcp.server"],
      "cwd": "/absolute/path/to/devops-brain",
      "env": {
        "DEVOPS_BRAIN_MODE": "mock"
      }
    },
    "devops-runbook": {
      "command": "python",
      "args": ["-m", "servers.runbook_mcp.server"],
      "cwd": "/absolute/path/to/devops-brain"
    },
    "devops-github": {
      "command": "python",
      "args": ["-m", "servers.github_mcp.server"],
      "cwd": "/absolute/path/to/devops-brain",
      "env": {
        "DEVOPS_BRAIN_MODE": "mock",
        "GITHUB_REPO": "your-org/your-repo"
      }
    },
    "devops-slack": {
      "command": "python",
      "args": ["-m", "servers.slack_mcp.server"],
      "cwd": "/absolute/path/to/devops-brain",
      "env": {
        "DEVOPS_BRAIN_MODE": "mock"
      }
    }
  }
}
```

## Test it

Restart Claude Desktop. In any chat, ask:

> Look at the active alerts and tell me what's happening on api-service.

Claude will discover your `list_active_alerts`, `get_service_logs`, and
`search_runbooks` tools and walk through the triage — same loop your
agent does, just driven by you instead of the autonomous main.py.

## Going remote (SSE + OAuth)

To deploy these for a team:

1. Switch the transport in each `server.py`:
   ```python
   mcp.run(transport="sse", host="0.0.0.0", port=8080)
   ```
2. Add FastMCP's auth dependency:
   ```python
   from mcp.server.auth import OAuthServerProvider
   mcp = FastMCP("github", auth=OAuthServerProvider(...))
   ```
3. Containerize and deploy to Railway/Fly/Render
4. Point Claude Desktop / your agent at `https://your-domain.com/sse`
