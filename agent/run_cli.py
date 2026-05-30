"""
CLI entrypoint. Run a chaos-injected incident end-to-end.

Uses run_multi_agent — triage_alerts() splits independent failures into groups
and spawns one agent per group in parallel. Single-failure scenarios behave
identically to before (1 group = 1 agent).

Usage:
    python -m agent.run_cli                # random scenario
    python -m agent.run_cli db_cascade     # force a specific scenario
    python -m agent.run_cli dual_failure    # 2 parallel agents
    python -m agent.run_cli triple_failure  # 3 parallel agents
    python -m agent.run_cli --list         # list scenarios
"""
import sys
import threading
from dotenv import load_dotenv

from agent.chaos import inject_random_chaos, inject_specific, ALL_SCENARIOS
from agent.core import run_multi_agent

_print_lock = threading.Lock()


def pretty_event(ev):
    t = ev["type"]
    # prefix with [INC-N] when multiple agents are running
    inc = ev.get("incident_total", 1)
    prefix = f"[INC-{ev['incident_id'] + 1}] " if inc > 1 else ""

    if t == "thinking":
        with _print_lock:
            print(f"\n🧠 {prefix}{ev['text'].strip()}\n")
    elif t == "tool_call":
        with _print_lock:
            print(f"  🔧 {prefix}[{ev['server']}] {ev['tool']}({_fmt(ev['input'])})")
    elif t == "tool_result":
        r = ev["result"]
        printed = r.get("_printed") if isinstance(r, dict) else None
        with _print_lock:
            if printed:
                print(f"     → {printed}")
            else:
                print(f"     → {str(r)[:120]}")
    elif t == "final":
        with _print_lock:
            print("\n" + "=" * 60)
            print(f"AGENT CONCLUSION {prefix}".strip())
            print("=" * 60)
            print(ev["text"].strip())


def _fmt(d: dict) -> str:
    return ", ".join(f"{k}={v}" for k, v in d.items())


def main():
    load_dotenv()
    args = sys.argv[1:]

    if "--list" in args:
        print("Available scenarios:")
        for fn in ALL_SCENARIOS:
            name = fn.__name__.replace("scenario_", "")
            print(f"  - {name}: {fn.__doc__.strip().splitlines()[0]}")
        return

    if args:
        state = inject_specific(args[0])
        print(f"[chaos] Forced scenario: {args[0]}")
    else:
        state = inject_random_chaos()
        print(f"[chaos] Random scenario injected (hidden from agent)")

    alert_summary = ", ".join(
        f"{a['alert_name']} on {a['service']}" for a in state.alerts
    )
    print(f"[chaos] Active alerts: {alert_summary}\n")
    print("=" * 60)
    print("Agent investigating...")
    print("=" * 60)

    results = run_multi_agent(state, on_event=pretty_event)

    # Grade all agents against ground truth (agents never saw this)
    print("\n" + "=" * 60)
    print("GROUND TRUTH (for grading — agent never saw this)")
    print("=" * 60)
    for r in results:
        gt = r["ground_truth"]
        print(f"Scenario:        {gt['scenario']}")
        print(f"True root cause: {gt['root_cause_service']}")
        print(f"Explanation:     {gt['root_cause_summary']}")


if __name__ == "__main__":
    main()
