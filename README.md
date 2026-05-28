# MCPOps — Autonomous SRE Agent

An AI agent that investigates production incidents and finds the **true root
cause** — not just the surface symptom. A chaos engine injects random, varied
failures (including cascading ones where the symptom and cause differ), and
the agent must reason its way to the answer.

## The interesting problem

Naive incident bots pattern-match: "CPU high → scale up". Real incidents are
harder because the symptom and the cause are often different services:

- `db_cascade` — api-service shows 88% CPU and high latency, but the real
  cause is slow DB queries upstream. The agent must trace the dependency.
- `partial_payment_failure` — payments failing, but CPU/memory are fine. It's
  a logic bug from a recent deploy; scaling would NOT help.
- `false_alarm` — a recovering blip the agent must NOT over-react to.

The agent is graded against ground truth it never sees.

## Quick start

```bash
pip install -r requirements.txt
cp .env.example .env          # paste your ANTHROPIC_API_KEY
python -m agent.run_cli       # random incident, runs in ~10s
```

Full instructions (incl. the React dashboard) are in RUN.md.

## Project layout

```
agent/
  chaos.py        chaos engine — injects random failure scenarios
  core.py         the 9 tools + the hand-written ReAct loop  ← read this
  run_cli.py      terminal entrypoint
backend/
  server.py       FastAPI — streams agent events to the frontend via SSE
frontend/         React + Vite dashboard (npm run dev)
servers/          the "deep-dive" path: the same 4 capabilities as real MCP
                  servers over stdio, pluggable into Claude Desktop
data/
  runbooks/       seed runbooks the agent can search
  mock_metrics/   fixtures used only by the servers/ path
docs/
  ARCHITECTURE.md, CLAUDE_DESKTOP.md
```

## Two implementations of the same idea (on purpose)

1. **`agent/` + `backend/` + `frontend/`** — the easy-to-run path. Tools run
   in-process but keep MCP server-grouping and prefix routing
   (`metrics__query_metric`). One command to start; powers the React UI.
2. **`servers/`** — the same 4 capabilities as real MCP servers over stdio,
   pluggable into Claude Desktop. The "correct" MCP deployment, for the
   architecture deep-dive in interviews (see docs/CLAUDE_DESKTOP.md).

Start with #1 to see it work; study #2 to understand MCP properly.

## What this demonstrates

- Agentic reasoning under uncertainty — root-cause analysis, not scripted steps
- Chaos engineering — randomized, unpredictable incident scenarios
- MCP architecture — 4 tool-servers with prefix-based routing
- A hand-written ReAct loop — fully visible, no framework magic
- Live event streaming to a React frontend via Server-Sent Events
