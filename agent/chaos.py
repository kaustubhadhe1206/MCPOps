"""
Chaos engine — the heart of the upgrade.

Instead of hardcoding "CPU is 94%", this randomly injects one of several
failure SCENARIOS into a simulated cluster state. Crucially, some scenarios
have a symptom that differs from the root cause, forcing the agent to
actually diagnose rather than pattern-match.

Each scenario defines:
  - what the agent will OBSERVE (the symptoms across metrics/logs)
  - what the actual ROOT CAUSE is (hidden from the agent)
  - which service is the real culprit vs which just looks bad

The agent never sees `root_cause`. It only sees metrics and logs, and has
to reason its way to the answer. We keep root_cause around only to grade
the agent afterward (see agent's self-report vs ground truth).
"""
import random
from dataclasses import dataclass, field


@dataclass
class ClusterState:
    """
    The simulated state of a cluster at one moment in time.
    The metrics/alerts/logs MCP server reads from this.
    """
    metrics: dict = field(default_factory=dict)      # service -> {metric: value}
    alerts: list = field(default_factory=list)        # firing alerts
    logs: dict = field(default_factory=dict)          # service -> [log lines]
    recent_deploys: list = field(default_factory=list)

    # Ground truth — NEVER exposed to the agent, used only for grading
    root_cause_service: str = ""
    root_cause_summary: str = ""
    scenario_name: str = ""


# Baseline healthy values for every service
SERVICES = ["api-service", "worker-service", "payment-service", "db-primary"]

HEALTHY = {
    "cpu_usage": 35.0,
    "memory_usage": 48.0,
    "error_rate": 0.002,
    "request_latency_p99": 120.0,   # ms
    "requests_per_second": 850.0,
}


def _healthy_state() -> ClusterState:
    """Build an all-green baseline cluster."""
    state = ClusterState()
    for svc in SERVICES:
        state.metrics[svc] = dict(HEALTHY)
        state.logs[svc] = [
            {"level": "info", "msg": f"{svc} healthy", "service": svc}
        ]
    return state


# ─────────────────────────────────────────────────────────────────────
# SCENARIOS — each is a function that mutates a healthy state into a
# broken one. Symptom-vs-cause complexity increases down the list.
# ─────────────────────────────────────────────────────────────────────

def scenario_simple_cpu(state: ClusterState) -> ClusterState:
    """TRIVIAL: api-service genuinely has a CPU problem. Symptom = cause."""
    s = state.metrics["api-service"]
    s["cpu_usage"] = 94.3
    state.alerts.append({
        "alert_name": "HighCPUUsage", "severity": "critical",
        "service": "api-service", "value": 94.3,
        "description": "CPU above 90% for 5+ minutes",
    })
    state.logs["api-service"] = [
        {"level": "warn", "service": "api-service",
         "msg": "CPU throttling detected, request queue growing"},
        {"level": "error", "service": "api-service",
         "msg": "Request timeout on /api/v1/feed (>5000ms)"},
    ]
    state.root_cause_service = "api-service"
    state.root_cause_summary = "Genuine CPU saturation on api-service from traffic spike"
    state.scenario_name = "simple_cpu"
    return state


def scenario_memory_leak(state: ClusterState) -> ClusterState:
    """MODERATE: worker-service memory climbing toward OOM."""
    s = state.metrics["worker-service"]
    s["memory_usage"] = 91.5
    s["cpu_usage"] = 62.0  # secondary symptom from GC pressure
    state.alerts.append({
        "alert_name": "HighMemoryUsage", "severity": "critical",
        "service": "worker-service", "value": 91.5,
        "description": "Memory above 90%, OOMKill imminent",
    })
    state.logs["worker-service"] = [
        {"level": "warn", "service": "worker-service",
         "msg": "GC pause 1200ms, heap 91% full"},
        {"level": "error", "service": "worker-service",
         "msg": "Allocation failed: unbounded cache 'user_sessions' at 2.1GB"},
    ]
    state.recent_deploys = [{
        "service": "worker-service", "sha": "b2f8a1c",
        "title": "feat: cache user sessions in memory",
        "deployed_at": "6 hours ago",
    }]
    state.root_cause_service = "worker-service"
    state.root_cause_summary = "Unbounded in-memory cache introduced 6h ago leaking memory"
    state.scenario_name = "memory_leak"
    return state


def scenario_db_cascade(state: ClusterState) -> ClusterState:
    """
    REALISTIC + HARD: api-service shows high CPU and latency — looks like
    an api-service problem. But the ROOT CAUSE is db-primary running slow
    queries. The agent must trace the dependency: api CPU is high because
    threads are blocked waiting on slow DB calls.

    This is the scenario that proves the agent can reason about causality.
    """
    # Symptom: api-service looks bad
    api = state.metrics["api-service"]
    api["cpu_usage"] = 88.0
    api["request_latency_p99"] = 4200.0
    api["error_rate"] = 0.06

    # Root cause: db-primary is actually the problem
    db = state.metrics["db-primary"]
    db["request_latency_p99"] = 3800.0   # queries are slow
    db["cpu_usage"] = 71.0

    state.alerts.append({
        "alert_name": "HighCPUUsage", "severity": "critical",
        "service": "api-service", "value": 88.0,
        "description": "CPU above 85%",
    })
    state.alerts.append({
        "alert_name": "SlowQueries", "severity": "warning",
        "service": "db-primary", "value": 3800.0,
        "description": "Query p99 latency above 3s",
    })

    state.logs["api-service"] = [
        {"level": "error", "service": "api-service",
         "msg": "Thread pool exhausted: 50/50 threads blocked on DB calls"},
        {"level": "error", "service": "api-service",
         "msg": "Connection wait timeout after 5000ms"},
    ]
    state.logs["db-primary"] = [
        {"level": "warn", "service": "db-primary",
         "msg": "Slow query: SELECT * FROM orders JOIN ... (3812ms), missing index on orders.user_id"},
        {"level": "warn", "service": "db-primary",
         "msg": "Lock wait timeout on orders table"},
    ]
    state.recent_deploys = [{
        "service": "api-service", "sha": "a3f9c2d",
        "title": "feat(api): expand order history query",
        "deployed_at": "45 minutes ago",
    }]
    state.root_cause_service = "db-primary"
    state.root_cause_summary = (
        "api-service CPU/latency is a SYMPTOM. Root cause is db-primary slow "
        "queries (missing index on orders.user_id), introduced by api deploy "
        "45min ago. api threads block on DB, inflating CPU."
    )
    state.scenario_name = "db_cascade"
    return state


def scenario_partial_payment_failure(state: ClusterState) -> ClusterState:
    """
    HARD: payment-service error rate up, but only correlates with a recent
    deploy. CPU/memory are fine — it's a logic bug, not a resource issue.
    Agent must NOT recommend scaling (the naive fix) and instead spot the deploy.
    """
    p = state.metrics["payment-service"]
    p["error_rate"] = 0.18          # 18% of payments failing
    p["cpu_usage"] = 41.0           # resources totally fine
    p["memory_usage"] = 53.0
    state.alerts.append({
        "alert_name": "ElevatedErrorRate", "severity": "critical",
        "service": "payment-service", "value": 0.18,
        "description": "Error rate above 15%",
    })
    state.logs["payment-service"] = [
        {"level": "error", "service": "payment-service",
         "msg": "NullPointerException in computeTax() for region=EU"},
        {"level": "error", "service": "payment-service",
         "msg": "Payment declined: tax calculation returned null for EU orders"},
    ]
    state.recent_deploys = [{
        "service": "payment-service", "sha": "c7e2d9f",
        "title": "refactor: new tax calculation module",
        "deployed_at": "20 minutes ago",
    }]
    state.root_cause_service = "payment-service"
    state.root_cause_summary = (
        "Logic bug (not resource): tax refactor deployed 20min ago throws NPE "
        "for EU region. Scaling would NOT help — needs rollback."
    )
    state.scenario_name = "partial_payment_failure"
    return state


def scenario_false_alarm(state: ClusterState) -> ClusterState:
    """
    TRICKY: a brief CPU blip that's already recovering. The right call is
    'no action needed, monitoring'. Tests whether the agent over-reacts.
    """
    s = state.metrics["api-service"]
    s["cpu_usage"] = 76.0  # elevated but below critical, and trending down
    state.alerts.append({
        "alert_name": "CPUWarning", "severity": "warning",
        "service": "api-service", "value": 76.0,
        "description": "CPU briefly touched 82%, now recovering",
    })
    state.logs["api-service"] = [
        {"level": "info", "service": "api-service",
         "msg": "Brief load spike from batch job, completed normally"},
    ]
    state.root_cause_service = "none"
    state.root_cause_summary = (
        "False alarm: transient batch-job spike, already recovering. "
        "Correct action is to monitor, NOT file a critical incident."
    )
    state.scenario_name = "false_alarm"
    return state


def scenario_triple_failure(state: ClusterState) -> ClusterState:
    """
    MULTI-AGENT (3): three fully independent failures simultaneously.
    api-service CPU spike, worker-service memory leak, payment-service tax NPE.
    triage_alerts() splits into 3 groups → 3 parallel agents.
    """
    # --- api-service: CPU spike from traffic surge ---
    a = state.metrics["api-service"]
    a["cpu_usage"] = 94.3
    a["request_latency_p99"] = 480.0
    state.alerts.append({
        "alert_name": "HighCPUUsage", "severity": "critical",
        "service": "api-service", "value": 94.3,
        "description": "CPU above 90% for 5+ minutes",
    })
    state.logs["api-service"] = [
        {"level": "warn", "service": "api-service",
         "msg": "CPU throttling detected, request queue growing"},
        {"level": "error", "service": "api-service",
         "msg": "Request timeout on /api/v1/feed (>5000ms)"},
    ]

    # --- worker-service: unbounded memory cache ---
    w = state.metrics["worker-service"]
    w["memory_usage"] = 91.5
    w["cpu_usage"] = 62.0
    state.alerts.append({
        "alert_name": "HighMemoryUsage", "severity": "critical",
        "service": "worker-service", "value": 91.5,
        "description": "Memory above 90%, OOMKill imminent",
    })
    state.logs["worker-service"] = [
        {"level": "error", "service": "worker-service",
         "msg": "Allocation failed: unbounded cache 'user_sessions' at 2.1GB"},
    ]

    # --- payment-service: tax logic NPE for EU region ---
    p = state.metrics["payment-service"]
    p["error_rate"] = 0.18
    state.alerts.append({
        "alert_name": "ElevatedErrorRate", "severity": "critical",
        "service": "payment-service", "value": 0.18,
        "description": "Error rate above 15%",
    })
    state.logs["payment-service"] = [
        {"level": "error", "service": "payment-service",
         "msg": "NullPointerException in computeTax() for region=EU"},
    ]

    state.recent_deploys = [
        {"service": "api-service", "sha": "f1a3c9e",
         "title": "feat(api): remove rate limiting for internal traffic", "deployed_at": "2 hours ago"},
        {"service": "worker-service", "sha": "b2f8a1c",
         "title": "feat: cache user sessions in memory", "deployed_at": "6 hours ago"},
        {"service": "payment-service", "sha": "c7e2d9f",
         "title": "refactor: new tax calculation module", "deployed_at": "20 minutes ago"},
    ]
    state.root_cause_service = "api-service + worker-service + payment-service"
    state.root_cause_summary = (
        "Three independent failures: api-service CPU from rate-limit removal (f1a3c9e) "
        "+ unbounded session cache OOM (worker-service, b2f8a1c) "
        "+ tax NPE for EU region (payment-service, c7e2d9f)"
    )
    state.scenario_name = "triple_failure"
    return state


def scenario_dual_failure(state: ClusterState) -> ClusterState:
    """
    MULTI-AGENT: two fully independent failures happening simultaneously.
    worker-service has an unbounded memory cache; payment-service has a tax NPE.
    These services share no dependencies, so triage_alerts() splits them into
    two separate incident groups, each handled by its own agent in parallel.
    """
    # --- worker-service: memory leak from session cache ---
    w = state.metrics["worker-service"]
    w["memory_usage"] = 91.5
    w["cpu_usage"] = 62.0
    state.alerts.append({
        "alert_name": "HighMemoryUsage", "severity": "critical",
        "service": "worker-service", "value": 91.5,
        "description": "Memory above 90%, OOMKill imminent",
    })
    state.logs["worker-service"] = [
        {"level": "error", "service": "worker-service",
         "msg": "Allocation failed: unbounded cache 'user_sessions' at 2.1GB"},
    ]

    # --- payment-service: tax logic NPE for EU region ---
    p = state.metrics["payment-service"]
    p["error_rate"] = 0.18
    state.alerts.append({
        "alert_name": "ElevatedErrorRate", "severity": "critical",
        "service": "payment-service", "value": 0.18,
        "description": "Error rate above 15%",
    })
    state.logs["payment-service"] = [
        {"level": "error", "service": "payment-service",
         "msg": "NullPointerException in computeTax() for region=EU"},
    ]

    state.recent_deploys = [
        {"service": "worker-service", "sha": "b2f8a1c",
         "title": "feat: cache user sessions in memory", "deployed_at": "6 hours ago"},
        {"service": "payment-service", "sha": "c7e2d9f",
         "title": "refactor: new tax calculation module", "deployed_at": "20 minutes ago"},
    ]
    state.root_cause_service = "worker-service + payment-service"
    state.root_cause_summary = (
        "Two independent failures: unbounded session cache (worker-service) "
        "+ tax NPE for EU region (payment-service)"
    )
    state.scenario_name = "dual_failure"
    return state


ALL_SCENARIOS = [
    scenario_simple_cpu,
    scenario_memory_leak,
    scenario_db_cascade,
    scenario_partial_payment_failure,
    scenario_false_alarm,
    scenario_dual_failure,
    scenario_triple_failure,
]


def inject_random_chaos(seed: int | None = None) -> ClusterState:
    """
    Pick a random scenario and return the broken cluster state.
    The agent will poll this state and have to figure out what's wrong.
    """
    if seed is not None:
        random.seed(seed)
    scenario = random.choice(ALL_SCENARIOS)
    return scenario(_healthy_state())


def inject_specific(scenario_name: str) -> ClusterState:
    """Force a specific scenario by name — useful for demos and tests."""
    mapping = {fn.__name__.replace("scenario_", ""): fn for fn in ALL_SCENARIOS}
    if scenario_name not in mapping:
        raise ValueError(f"Unknown scenario '{scenario_name}'. "
                         f"Options: {list(mapping.keys())}")
    return mapping[scenario_name](_healthy_state())
