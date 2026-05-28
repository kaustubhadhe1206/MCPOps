# Architecture

This doc explains the *why* behind every design choice. Read this before
diving into code.

---

## 1. Why 4 MCP servers instead of 1?

The point of MCP is that each server represents a **capability domain** owned
by someone. In a real org:

- The infra team owns metrics
- The platform team owns GitHub integrations
- The communications team owns Slack
- The SRE team owns runbooks

Each team can ship their MCP server independently. The agent doesn't care —
it discovers capabilities at runtime. By building 4 servers, you're modeling
how MCP actually gets deployed at companies like Block and Bloomberg.

---

## 2. MCP primitives, and where each is used

MCP has three primitives:

| Primitive  | What it is                              | Where we use it                            |
|------------|-----------------------------------------|--------------------------------------------|
| `tool`     | LLM-callable function with side effects | All servers: query_metric, create_issue... |
| `resource` | Read-only data the LLM can fetch        | runbook_mcp exposes runbooks as resources  |
| `prompt`   | Pre-canned prompt templates             | runbook_mcp ships an "incident triage" prompt |

The Metrics server is tools-only. The Runbook server uses all three. The
GitHub and Slack servers are tools + OAuth. This gives you exposure to every
primitive across the codebase.

---

## 3. Elicitation (the 2025 spec feature most devs don't know)

Normally an MCP tool call is one-shot: agent calls, server returns.
Elicitation lets the server pause mid-call and ask the agent for more info.

Example in `metrics_mcp/server.py`:

```
agent: query_metric("cpu_usage")          # no time range given
server: <elicit> "What time range? options: 15m, 1h, 24h"
agent: "last 15m"
server: returns the actual metric data
```

This is huge for recruiters because:
1. Almost no public MCP projects implement it
2. It shows you read the 2025 spec, not just the launch blog post
3. It mirrors how real APIs handle ambiguous queries

---

## 4. Multi-server orchestration — how the agent picks the right tool

The naive approach: hardcode which server has which tool.
The MCP approach: the agent discovers tools at startup.

In `agent/mcp_client.py`, `MCPClientPool.connect_all()` calls `list_tools()`
on every server. Each tool comes back with a `server_id` prefix
(`metrics__query_metric`, `github__create_issue`...). When Claude calls
`github__create_issue`, the pool routes it to the right server.

This is the same pattern Claude Desktop uses internally.

---

## 5. ReAct loop with LangGraph

LangGraph models the agent as a state machine:

```
[think] --tool_call?--> [act] --result--> [think] --done?--> [END]
   ^                                          |
   └──────────────────────────────────────────┘
```

- `think` = Claude decides what to do next (call a tool, or finish)
- `act` = the MCP pool executes the chosen tool
- Loop until Claude says "done" (no more tool calls)

We use `langgraph.prebuilt.create_react_agent` because it's battle-tested.
Tools are built as LangChain `StructuredTool`s in `agent/core.py::build_tools()`,
preserving the `server__toolname` routing concept. LangGraph's `ToolNode` handles
execution; the stream is parsed in `run_agent()` to emit `thinking`, `tool_call`,
`tool_result`, and `final` events to the frontend via the `on_event` callback.

---

## 6. Observability

Every MCP call is wrapped with a `@traced` decorator that logs:
- Server, tool name, arguments
- Latency
- Result size
- Errors

In production you'd send these to LangFuse (commented-out integration in
`agent/tracing.py`). For local dev, we just print structured JSON.

---

## 7. What's mocked vs real?

For local dev, everything below the MCP layer is mocked, because the point
of the project is the **MCP architecture**, not Prometheus knowledge.

| Component      | Local (default)    | Production            |
|----------------|--------------------|----------------------|
| Prometheus     | JSON fixtures      | Real Prometheus API  |
| GitHub         | Print to stdout    | Real GitHub REST API |
| Slack          | Print to stdout    | Slack Web API        |
| Runbook store  | Local markdown     | S3 or Notion         |
| LangFuse       | stdout JSON        | LangFuse cloud       |

Flip `USE_REAL_APIS=true` in `.env` to use real APIs (you'd need OAuth tokens).
