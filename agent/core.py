"""
The agent core — reads from a live (chaos-injected) cluster state and
diagnoses the incident.

Uses LangGraph's prebuilt create_react_agent with a hand-written tool surface
that mirrors the MCP server grouping. Each tool is prefixed with its owning
server ID (metrics__, github__ etc.) so the routing concept holds.

Events flow through an on_event callback for SSE streaming to the frontend.
"""
import os
import json
import threading
from typing import Optional

import httpx

from langchain_anthropic import ChatAnthropic
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import StructuredTool
from langgraph.prebuilt import create_react_agent

from agent.chaos import ClusterState
from agent.runbook_rag import search as rag_search


# ─────────────────────────────────────────────────────────────────────
# TOOLS — grouped by their owning MCP "server". In the full project each
# group lives in its own subprocess; here they're in-process but the
# server_id tag preserves the routing/namespacing concept.
# ─────────────────────────────────────────────────────────────────────

_METRIC_BASELINE = {
    "cpu_usage":           35.0,
    "memory_usage":        48.0,
    "error_rate":          0.002,
    "request_latency_p99": 120.0,
    "requests_per_second": 850.0,
}

_METRIC_THRESHOLD = {
    "cpu_usage":           80.0,
    "memory_usage":        85.0,
    "error_rate":          0.05,
    "request_latency_p99": 500.0,
}


_SERVICE_DEPS: dict[str, set[str]] = {
    "api-service":     {"db-primary"},
    "db-primary":      {"api-service"},
    "worker-service":  set(),
    "payment-service": set(),
}


def triage_alerts(state: ClusterState) -> list[ClusterState]:
    """Split alerts into independent incident groups via connected-component BFS."""
    alerting = {a["service"] for a in state.alerts}
    visited: set[str] = set()
    groups: list[set[str]] = []

    for svc in alerting:
        if svc in visited:
            continue
        group: set[str] = {svc}
        queue = [svc]
        while queue:
            cur = queue.pop()
            visited.add(cur)
            for neighbor in _SERVICE_DEPS.get(cur, set()):
                if neighbor in alerting and neighbor not in visited:
                    group.add(neighbor)
                    queue.append(neighbor)
        groups.append(group)

    sub_states = []
    for i, group in enumerate(groups):
        sub = ClusterState(
            metrics=state.metrics,
            alerts=[a for a in state.alerts if a["service"] in group],
            logs=state.logs,
            recent_deploys=state.recent_deploys,
            root_cause_service=state.root_cause_service,
            root_cause_summary=state.root_cause_summary,
            scenario_name=f"{state.scenario_name}__group{i}",
        )
        sub_states.append(sub)
    return sub_states or [state]


def build_tools(state: ClusterState) -> list[StructuredTool]:
    """Build LangChain StructuredTools bound to the live cluster state."""

    # ---- metrics server ----
    def metrics__list_active_alerts(severity: str = "all") -> list:
        """List currently firing alerts. severity: all|critical|warning"""
        if severity == "all":
            return state.alerts
        return [a for a in state.alerts if a["severity"] == severity]

    def metrics__get_all_services() -> list:
        """List all services in the cluster. Call this first to know what exists."""
        return list(state.metrics.keys())

    def metrics__query_metric(service: str, metric_name: str) -> dict:
        """Get one metric for one service. metrics: cpu_usage, memory_usage, error_rate, request_latency_p99, requests_per_second. Returns value, baseline, and status (normal|elevated)."""
        svc = state.metrics.get(service)
        if not svc:
            return {"error": f"unknown service '{service}'"}
        if metric_name not in svc:
            return {"error": f"unknown metric '{metric_name}'"}
        value = svc[metric_name]
        threshold = _METRIC_THRESHOLD.get(metric_name)
        status = "elevated" if threshold and value > threshold else "normal"
        return {
            "service": service,
            "metric": metric_name,
            "value": value,
            "baseline": _METRIC_BASELINE.get(metric_name),
            "status": status,
        }

    def metrics__get_service_logs(service: str) -> list:
        """Get recent logs for a service. Logs often reveal the real cause."""
        return state.logs.get(service, [{"info": f"no logs for {service}"}])

    # ---- github server ----
    def github__search_recent_deploys() -> list:
        """Find recent deploys. Incidents often correlate with a recent deploy."""
        return state.recent_deploys or [{"info": "no recent deploys"}]

    def github__create_issue(title: str, body: str, labels: Optional[list] = None) -> dict:
        """File a GitHub issue documenting the incident."""
        labels = labels or []
        if os.getenv("DEVOPS_BRAIN_MODE", "mock") != "real":
            return {
                "success": True,
                "issue_number": 1042,
                "url": "https://github.com/your-org/your-repo/issues/1042",
                "title": title,
                "labels": labels,
                "_printed": f"[GitHub] Issue #1042 created: {title}",
            }
        repo = os.getenv("GITHUB_REPO", "your-org/your-repo")
        resp = httpx.post(
            f"https://api.github.com/repos/{repo}/issues",
            headers={
                "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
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
            "_printed": f"[GitHub] Issue #{data['number']} created: {data['title']} — {data['html_url']}",
        }

    # ---- slack server ----
    def slack__page_oncall(severity: str, summary: str) -> dict:
        """Notify on-call via Slack. severity: critical|warning|info"""
        channel = os.getenv("SLACK_CHANNEL", "#incidents")
        if os.getenv("DEVOPS_BRAIN_MODE", "mock") != "real":
            return {
                "success": True,
                "channel": channel,
                "_printed": f"[Slack] Paged on-call ({severity}): {summary}",
            }
        mention = {"critical": "<!channel> ", "warning": "<!here> "}.get(severity, "")
        text = f"{mention}[{severity.upper()}] {summary}"
        resp = httpx.post(
            "https://slack.com/api/chat.postMessage",
            headers={
                "Authorization": f"Bearer {os.environ['SLACK_BOT_TOKEN']}",
                "Content-Type": "application/json; charset=utf-8",
            },
            json={"channel": channel, "text": text},
            timeout=30,
        )
        data = resp.json()
        if not data.get("ok"):
            return {"success": False, "error": data.get("error"),
                    "_printed": f"[Slack] Failed to page ({data.get('error')})"}
        return {
            "success": True,
            "channel": channel,
            "ts": data["ts"],
            "_printed": f"[Slack] Paged on-call ({severity}) in {channel}",
        }

    # ---- runbook server ----
    def runbook__search_runbooks(query: str) -> list:
        """Search the runbook library semantically for similar past incidents."""
        results = rag_search(query)
        return results or [{"info": "no matching runbook — consider creating one"}]

    def runbook__create_runbook(slug: str, title: str, symptom: str,
                                root_cause: str, fix: str) -> dict:
        """Write a new runbook after resolving a novel incident."""
        return {
            "success": True,
            "slug": slug,
            "_printed": f"[Runbook] Created '{slug}': {title}",
        }

    fns = [
        metrics__list_active_alerts,
        metrics__get_all_services,
        metrics__query_metric,
        metrics__get_service_logs,
        github__search_recent_deploys,
        github__create_issue,
        slack__page_oncall,
        runbook__search_runbooks,
        runbook__create_runbook,
    ]
    return [
        StructuredTool.from_function(func=fn, name=fn.__name__)
        for fn in fns
    ]


SYSTEM_PROMPT = """You are MCPOps, an autonomous SRE agent responding to a production incident.

You do NOT know in advance what is wrong. An alert has fired, but the symptom
is not necessarily the root cause. Your job is to investigate and find the
TRUE root cause, then respond appropriately.

Investigation procedure:
1. List active alerts and all services to orient yourself.
2. Query metrics across services — don't trust the alert blindly. The service
   that LOOKS bad may be a victim of a problem elsewhere (e.g. high API CPU
   caused by slow downstream DB queries).
3. Read logs — they usually reveal the real cause.
4. Check recent deploys — many incidents correlate with a recent deploy.
5. Form a hypothesis about the ROOT CAUSE with a confidence level.
6. Respond proportionally:
   - Real incident: file a GitHub issue AND page on-call, then write a runbook.
   - Symptom-vs-cause case: make sure your issue names the ACTUAL root cause,
     not just the surface symptom.
   - False alarm / already recovering: do NOT file a critical incident or
     over-react. Note it and recommend monitoring.

Be decisive and use tools. When finished, end with a short structured summary:
ROOT CAUSE: <service> — <one line>
CONFIDENCE: <low|medium|high>
ACTION TAKEN: <what you did and why>
"""


def run_agent(state: ClusterState, max_steps: int = 15, on_event=None) -> dict:
    """
    Run the LangGraph ReAct agent against the live cluster state.

    on_event: optional callback(event_dict) for streaming to the frontend.
              Event types: 'thinking', 'tool_call', 'tool_result', 'final'.

    Returns a dict with the final summary + full event trace.
    """
    tools = build_tools(state)
    model = ChatAnthropic(
        model="claude-sonnet-4-6",
        api_key=os.environ["ANTHROPIC_API_KEY"],
        max_tokens=2000,
        timeout=120,
        max_retries=2,
    )
    graph = create_react_agent(model=model, tools=tools, prompt=SYSTEM_PROMPT)

    initial_message = (
        "An alert has fired in production. Investigate and respond.\n\n"
        f"Initial alert: {json.dumps(state.alerts[0] if state.alerts else {}, indent=2)}"
    )

    trace = []
    final_text = "Reached max steps without concluding."

    def emit(ev):
        trace.append(ev)
        if on_event:
            on_event(ev)

    # Each ReAct step = 1 agent node + 1 tools node = 2 graph steps.
    # +1 for the final agent node that produces no tool calls.
    config = {"recursion_limit": max_steps * 2 + 1}

    print("[agent] Calling Anthropic API...", flush=True)
    try:
        for chunk in graph.stream(
            {"messages": [HumanMessage(content=initial_message)]},
            stream_mode="updates",
            config=config,
        ):
            print(f"[agent] chunk keys: {list(chunk.keys())}", flush=True)  # TEMP DIAGNOSTIC
            if "agent" in chunk:
                for msg in chunk["agent"]["messages"]:
                    if not isinstance(msg, AIMessage):
                        continue

                    # content can be a str or a list of blocks (Claude's tool-use response)
                    content = msg.content
                    if isinstance(content, str):
                        text = content.strip()
                    elif isinstance(content, list):
                        text = " ".join(
                            b["text"] for b in content
                            if isinstance(b, dict) and b.get("type") == "text"
                        ).strip()
                    else:
                        text = ""

                    if text:
                        if msg.tool_calls:
                            emit({"type": "thinking", "text": text})
                        else:
                            final_text = text
                            emit({"type": "final", "text": text})

                    for tc in msg.tool_calls:
                        server_id = tc["name"].split("__")[0]
                        emit({
                            "type": "tool_call",
                            "server": server_id,
                            "tool": tc["name"],
                            "input": tc["args"],
                        })

            if "tools" in chunk:
                for msg in chunk["tools"]["messages"]:
                    if not isinstance(msg, ToolMessage):
                        continue
                    try:
                        result = json.loads(msg.content)
                    except (json.JSONDecodeError, TypeError):
                        result = msg.content
                    emit({"type": "tool_result", "tool": msg.name, "result": result})

    except Exception as e:
        print(f"\n[agent] STREAM ERROR: {type(e).__name__}: {e}", flush=True)
        raise

    return {
        "summary": final_text,
        "trace": trace,
        "ground_truth": {
            "root_cause_service": state.root_cause_service,
            "root_cause_summary": state.root_cause_summary,
            "scenario": state.scenario_name,
        },
    }


def run_multi_agent(state: ClusterState, max_steps: int = 15, on_event=None) -> list[dict]:
    """
    Triage alerts into independent incident groups and run one agent per group in parallel.
    Events are tagged with incident_id and incident_total for the frontend.
    """
    groups = triage_alerts(state)
    results: list[dict | None] = [None] * len(groups)
    threads = []

    for i, sub_state in enumerate(groups):
        def worker(idx: int, gs: ClusterState):
            def tagged_event(ev: dict):
                if on_event:
                    on_event({**ev, "incident_id": idx, "incident_total": len(groups)})
            results[idx] = run_agent(gs, max_steps=max_steps, on_event=tagged_event)

        t = threading.Thread(target=worker, args=(i, sub_state), daemon=True)
        threads.append(t)
        t.start()

    for t in threads:
        t.join()

    return [r for r in results if r is not None]