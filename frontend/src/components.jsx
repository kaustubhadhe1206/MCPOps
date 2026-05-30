const BADGE = {
  metrics: "b-metrics",
  github:  "b-github",
  slack:   "b-slack",
  runbook: "b-runbook",
};

function hms(ts) {
  if (!ts) return "";
  const d = new Date(ts);
  return d.toTimeString().slice(0, 8);
}

function fmtArgs(d) {
  return Object.entries(d || {})
    .map(([k, v]) => `${k}=${typeof v === "string" ? `"${v}"` : JSON.stringify(v)}`)
    .join(", ");
}

function preview(r) {
  const s = typeof r === "string" ? r : JSON.stringify(r);
  return s.length > 180 ? s.slice(0, 180) + "…" : s;
}

const INC_COLORS = ["inc-0", "inc-1", "inc-2"];

function IncBadge({ ev }) {
  if (ev.incident_total == null || ev.incident_total <= 1) return null;
  const cls = INC_COLORS[ev.incident_id % INC_COLORS.length];
  return (
    <span className={`ev-inc-badge ${cls}`}>
      INC-{ev.incident_id + 1}
    </span>
  );
}

export function EventRow({ ev }) {
  if (ev.type === "thinking") {
    return (
      <div className="ev ev-think">
        <div className="ev-meta">
          <IncBadge ev={ev} />
          <span className="ev-tag">THINK</span>
          <span className="ev-ts">{hms(ev.ts)}</span>
        </div>
        <div className="ev-body">{ev.text.trim()}</div>
      </div>
    );
  }

  if (ev.type === "tool_call") {
    const toolName = ev.tool.split("__")[1] || ev.tool;
    return (
      <div className="ev ev-call">
        <div className="ev-meta">
          <IncBadge ev={ev} />
          <span className={`ev-badge ${BADGE[ev.server] || "b-metrics"}`}>
            {ev.server.toUpperCase()}
          </span>
          <span className="ev-ts">{hms(ev.ts)}</span>
        </div>
        <div className="ev-body">
          <span className="ev-call-fn">{toolName}</span>
          <span className="ev-call-args">({fmtArgs(ev.input)})</span>
        </div>
      </div>
    );
  }

  if (ev.type === "tool_result") {
    const printed = ev.result?._printed;
    return (
      <div className="ev-result">
        <div className="ev-result-text">← {printed || preview(ev.result)}</div>
      </div>
    );
  }

  if (ev.type === "error") {
    return (
      <div className="ev ev-error">
        <div className="ev-meta">
          <span className="ev-tag">ERROR</span>
        </div>
        <div className="ev-body">{ev.text}</div>
      </div>
    );
  }

  return null;
}

export function extractRootCause(text) {
  const m = text.match(/ROOT CAUSE:\s*([a-z0-9_-]+)/i);
  return m ? m[1] : null;
}
