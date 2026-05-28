"""
FastAPI backend for the React frontend.

Exposes:
  GET  /api/scenarios          -> list available chaos scenarios
  POST /api/run                -> run an incident, stream events via SSE

The frontend hits /api/run, and we stream each agent event (thinking,
tool_call, tool_result, final) as it happens so the UI shows the agent
working in real time.

Run with:
    uvicorn backend.server:app --reload --port 8000
"""
import json
import queue
import threading

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from dotenv import load_dotenv

from agent.chaos import inject_random_chaos, inject_specific, ALL_SCENARIOS
from agent.core import run_agent

load_dotenv()

app = FastAPI(title="MCPOps")

# Allow the React dev server to call us
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class RunRequest(BaseModel):
    scenario: str | None = None  # None => random


@app.get("/api/scenarios")
def list_scenarios():
    return {
        "scenarios": [
            {"name": fn.__name__.replace("scenario_", ""),
             "description": fn.__doc__.strip().splitlines()[0]}
            for fn in ALL_SCENARIOS
        ]
    }


@app.post("/api/run")
def run(req: RunRequest):
    """
    Run an incident and stream events as Server-Sent Events.
    Each line: data: {json}\n\n
    """
    if req.scenario:
        state = inject_specific(req.scenario)
    else:
        state = inject_random_chaos()

    # The agent runs in a thread; events flow through a queue to the stream.
    q: queue.Queue = queue.Queue()
    DONE = object()

    def on_event(ev):
        q.put(ev)

    def worker():
        try:
            result = run_agent(state, on_event=on_event)
            # send ground truth as a final grading event
            q.put({"type": "ground_truth", **result["ground_truth"]})
        except Exception as e:
            q.put({"type": "error", "text": str(e)})
        finally:
            q.put(DONE)

    threading.Thread(target=worker, daemon=True).start()

    def event_stream():
        # send the initial alert immediately so the UI has context
        first_alert = state.alerts[0] if state.alerts else {}
        yield f"data: {json.dumps({'type': 'alert', 'alert': first_alert})}\n\n"
        while True:
            ev = q.get()
            if ev is DONE:
                yield f"data: {json.dumps({'type': 'done'})}\n\n"
                break
            yield f"data: {json.dumps(ev)}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.get("/")
def root():
    return {"service": "MCPOps", "docs": "/docs"}
