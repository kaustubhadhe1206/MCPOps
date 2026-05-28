# How to run MCPOps

Everything needs only an Anthropic API key.

## Setup (once)

```bash
pip install -r requirements.txt
cp .env.example .env
# edit .env and paste your ANTHROPIC_API_KEY
```

---

## Option 1 — Terminal (fastest, ~10 seconds)

```bash
python -m agent.run_cli              # random incident
python -m agent.run_cli db_cascade   # force a specific scenario
python -m agent.run_cli --list       # list all scenarios
```

Watch the agent reason, call tools, and conclude — then see the ground
truth it was graded against.

---

## Option 2 — React dashboard (for demos)

Terminal 1 — backend:
```bash
uvicorn backend.server:app --reload --port 8000
```

Terminal 2 — frontend:
```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. Pick a scenario (or random), hit
"Trigger incident", and watch the agent investigate live with a
correct/incorrect grade at the end.

> Vite proxies /api → localhost:8000, so no CORS setup is needed.

---

## The 5 chaos scenarios

| Scenario | Difficulty | The catch |
|----------|-----------|-----------|
| simple_cpu | trivial | symptom = cause |
| memory_leak | moderate | tied to a recent deploy |
| db_cascade | hard | api LOOKS broken; real cause is the DB |
| partial_payment_failure | hard | a logic bug, not a resource issue |
| false_alarm | tricky | agent must NOT over-react |

`db_cascade` and `false_alarm` are the best demos — they prove the agent
reasons about root cause instead of pattern-matching the symptom.

---

## Option 3 — MCP servers in Claude Desktop (deep-dive)

The `servers/` folder holds the same capabilities as real MCP servers.
See docs/CLAUDE_DESKTOP.md to register them in Claude Desktop and drive
the tools manually from a chat. This is the path to walk through when
explaining MCP architecture in an interview.
