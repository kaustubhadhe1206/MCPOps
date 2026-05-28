"""
Metrics MCP server.

Exposes tools for querying system metrics from Prometheus.
This is the SIMPLEST server in the project — start reading here.

What it teaches:
- FastMCP basic pattern: decorate a function with @mcp.tool
- Tool input schemas via type hints + docstrings
- MCP elicitation: server asks agent for more info when query is ambiguous
- Mock-vs-real backend pattern (used across all 4 servers)
"""
import os
import json
from pathlib import Path
from typing import Literal

from mcp.server.fastmcp import FastMCP, Context

# FastMCP auto-generates JSON-RPC handlers from these function signatures.
# The name "metrics" becomes the server's identifier.
mcp = FastMCP("metrics")

# Where mock metric data lives — used when DEVOPS_BRAIN_MODE=mock
MOCK_DATA_DIR = Path(__file__).parent.parent.parent / "data" / "mock_metrics"
MODE = os.getenv("DEVOPS_BRAIN_MODE", "mock")


# ─────────────────────────────────────────────────────────────────────
# TOOLS — these are what Claude (the agent) can call
# ─────────────────────────────────────────────────────────────────────

@mcp.tool()
async def query_metric(
    metric_name: str,
    time_range: Literal["15m", "1h", "6h", "24h"] | None = None,
    ctx: Context = None,
) -> dict:
    """
    Query a metric over a time range.

    Examples of metric_name: cpu_usage, memory_usage, request_latency_p99,
    error_rate, requests_per_second.

    If time_range is not provided, the server will ELICIT (ask) the agent
    to specify one before proceeding. This is the 2025 MCP spec feature
    that lets servers handle ambiguous queries gracefully.
    """
    # ── ELICITATION: ask agent for missing input ──────────────────
    # This is the cool part. When the agent calls query_metric without
    # a time_range, instead of erroring or defaulting, we pause and
    # ask the agent itself for the missing value.
    if time_range is None:
        result = await ctx.elicit(
            message=(
                f"No time range specified for metric '{metric_name}'. "
                f"Please specify one of: 15m, 1h, 6h, 24h"
            ),
            schema={
                "type": "object",
                "properties": {
                    "time_range": {
                        "type": "string",
                        "enum": ["15m", "1h", "6h", "24h"],
                    }
                },
                "required": ["time_range"],
            },
        )
        time_range = result.content["time_range"]
        await ctx.info(f"Agent clarified time_range={time_range}")

    if MODE == "mock":
        return _mock_query(metric_name, time_range)
    else:
        return await _real_query_prometheus(metric_name, time_range)


@mcp.tool()
async def list_active_alerts(severity: Literal["all", "critical", "warning"] = "all") -> list[dict]:
    """
    List currently firing alerts. Filter by severity if needed.
    Returns a list of dicts with: alert_name, severity, service, started_at, value.
    """
    if MODE == "mock":
        alerts_file = MOCK_DATA_DIR / "active_alerts.json"
        alerts = json.loads(alerts_file.read_text())
        if severity != "all":
            alerts = [a for a in alerts if a["severity"] == severity]
        return alerts
    else:
        return await _real_query_alertmanager(severity)


@mcp.tool()
async def get_service_logs(
    service: str,
    minutes_ago: int = 15,
    level: Literal["all", "error", "warn"] = "error",
) -> list[dict]:
    """
    Fetch recent log lines for a service. Defaults to last 15 minutes of errors.
    """
    if MODE == "mock":
        logs_file = MOCK_DATA_DIR / f"logs_{service}.json"
        if not logs_file.exists():
            return [{"warning": f"No mock logs for service '{service}'"}]
        return json.loads(logs_file.read_text())
    else:
        return await _real_fetch_logs(service, minutes_ago, level)


# ─────────────────────────────────────────────────────────────────────
# Mock implementations — replaced with real API calls in production
# ─────────────────────────────────────────────────────────────────────

def _mock_query(metric_name: str, time_range: str) -> dict:
    """Return realistic-looking metric data from JSON fixtures."""
    fixture = MOCK_DATA_DIR / f"metric_{metric_name}.json"
    if not fixture.exists():
        return {
            "metric": metric_name,
            "time_range": time_range,
            "warning": f"No mock data for metric '{metric_name}'",
            "datapoints": [],
        }
    data = json.loads(fixture.read_text())
    return {
        "metric": metric_name,
        "time_range": time_range,
        **data,
    }


async def _real_query_prometheus(metric_name: str, time_range: str) -> dict:
    """
    Production path: query Prometheus HTTP API.
    Stub here — fill in with httpx.AsyncClient calls to PROMETHEUS_URL.
    """
    import httpx
    url = os.getenv("PROMETHEUS_URL", "http://localhost:9090")
    async with httpx.AsyncClient() as client:
        # Example PromQL query — adjust to your actual setup
        resp = await client.get(
            f"{url}/api/v1/query_range",
            params={"query": metric_name, "step": "30s"},
        )
        return resp.json()


async def _real_query_alertmanager(severity: str) -> list[dict]:
    """Production: hit Alertmanager API."""
    raise NotImplementedError("Implement Alertmanager call for production use")


async def _real_fetch_logs(service: str, minutes_ago: int, level: str) -> list[dict]:
    """Production: hit Loki / CloudWatch / Datadog logs API."""
    raise NotImplementedError("Implement log API call for production use")


# ─────────────────────────────────────────────────────────────────────
# Entrypoint — runs the server over stdio transport
# ─────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    # stdio transport is what Claude Desktop uses. For remote MCP,
    # FastMCP also supports SSE — just call mcp.run(transport="sse").
    mcp.run(transport="stdio")
