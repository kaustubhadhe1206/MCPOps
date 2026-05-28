"""
CLI entrypoint. Run a single chaos-injected incident end-to-end.

Usage:
    python -m agent.run_cli                # random scenario
    python -m agent.run_cli db_cascade     # force a specific scenario
    python -m agent.run_cli --list         # list scenarios

Scenarios: simple_cpu, memory_leak, db_cascade,
           partial_payment_failure, false_alarm
"""
import sys
from dotenv import load_dotenv

from agent.chaos import inject_random_chaos, inject_specific, ALL_SCENARIOS
from agent.core import run_agent


def pretty_event(ev):
    t = ev["type"]
    if t == "thinking":
        print(f"\n🧠 {ev['text'].strip()}\n")
    elif t == "tool_call":
        print(f"  🔧 [{ev['server']}] {ev['tool']}({_fmt(ev['input'])})")
    elif t == "tool_result":
        r = ev["result"]
        printed = r.get("_printed") if isinstance(r, dict) else None
        if printed:
            print(f"     → {printed}")
        else:
            preview = str(r)[:120]
            print(f"     → {preview}")
    elif t == "final":
        print("\n" + "=" * 60)
        print("AGENT CONCLUSION")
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

    print(f"[chaos] Alert the agent will see: "
          f"{state.alerts[0]['alert_name']} on {state.alerts[0]['service']}\n")
    print("=" * 60)
    print("Agent investigating...")
    print("=" * 60)

    result = run_agent(state, on_event=pretty_event)

    # Grade the agent against ground truth (the agent never saw this)
    gt = result["ground_truth"]
    print("\n" + "=" * 60)
    print("GROUND TRUTH (for grading — agent never saw this)")
    print("=" * 60)
    print(f"Scenario:        {gt['scenario']}")
    print(f"True root cause: {gt['root_cause_service']}")
    print(f"Explanation:     {gt['root_cause_summary']}")


if __name__ == "__main__":
    main()
