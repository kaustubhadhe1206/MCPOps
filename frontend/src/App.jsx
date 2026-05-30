import { useState, useEffect, useRef } from "react";
import { useIncidentRun, fetchScenarios } from "./useIncidentRun.js";
import { EventRow, extractRootCause } from "./components.jsx";

function fmtElapsed(s) {
  const m = Math.floor(s / 60).toString().padStart(2, "0");
  const sec = (s % 60).toString().padStart(2, "0");
  return `${m}:${sec}`;
}

export default function App() {
  const [scenarios, setScenarios] = useState([]);
  const [picked, setPicked] = useState("");
  const { events, alert, groundTruth, running, run } = useIncidentRun();
  const feedRef = useRef(null);
  const timerRef = useRef(null);
  const [incidentId, setIncidentId] = useState(null);
  const [elapsed, setElapsed] = useState(0);

  useEffect(() => { fetchScenarios().then(setScenarios); }, []);

  useEffect(() => {
    if (feedRef.current) {
      feedRef.current.scrollTop = feedRef.current.scrollHeight;
    }
  }, [events]);

  useEffect(() => {
    if (running) {
      setElapsed(0);
      timerRef.current = setInterval(() => setElapsed((e) => e + 1), 1000);
    } else {
      clearInterval(timerRef.current);
    }
    return () => clearInterval(timerRef.current);
  }, [running]);

  const handleRun = () => {
    setIncidentId(`INC-${Math.random().toString(36).slice(2, 8).toUpperCase()}`);
    run(picked);
  };

  // alert is now an array (or null). derive single/multi state.
  const alerts = alert ? (Array.isArray(alert) ? alert : [alert]) : [];
  const incidentCount = events.reduce((max, e) =>
    e.incident_total != null ? Math.max(max, e.incident_total) : max, 1);

  const finalEvents = events.filter((e) => e.type === "final");
  const finalEvent = finalEvents[finalEvents.length - 1] || null;
  const concludedService = finalEvent ? extractRootCause(finalEvent.text) : null;
  const matched =
    groundTruth && concludedService
      ? concludedService.toLowerCase().includes(groundTruth.root_cause_service.toLowerCase()) ||
        groundTruth.root_cause_service === "none"
      : null;

  const statusCls = running ? "s-live"
    : groundTruth ? (matched ? "s-ok" : "s-miss")
    : "s-idle";

  const statusLabel = running ? "INVESTIGATING"
    : groundTruth ? (matched ? "RESOLVED · CORRECT" : "RESOLVED · MISSED")
    : "STANDBY";

  return (
    <div className="shell">
      {/* ── TOP BAR ── */}
      <div className={`topbar${running ? " topbar-live" : ""}`}>
        <div className="topbar-left">
          <span className="brand">MCPOPS</span>
          <span className="brand-sub">autonomous sre agent</span>
        </div>

        <div className="topbar-center">
          {incidentId && <span className="incident-id">{incidentId}</span>}
          {incidentCount > 1 && (
            <span className="incident-count">{incidentCount} parallel agents</span>
          )}
        </div>

        <div className="topbar-right">
          {running && <span className="elapsed">{fmtElapsed(elapsed)}</span>}
          <div className={`status-pill ${statusCls}`}>
            <span className="status-dot" />
            {statusLabel}
          </div>
        </div>
      </div>

      {/* ── WORKSPACE ── */}
      <div className="workspace">
        {/* ── SIDEBAR ── */}
        <aside className="sidebar">
          <div className="sb-section">
            <div className="sb-label">Scenario</div>
            <select
              className="scenario-select"
              value={picked}
              onChange={(e) => setPicked(e.target.value)}
              disabled={running}
            >
              <option value="">Random (hidden from agent)</option>
              {scenarios.map((s) => (
                <option key={s.name} value={s.name}>{s.name}</option>
              ))}
            </select>
            <button
              className={`trigger-btn${running ? " running" : ""}`}
              onClick={handleRun}
              disabled={running}
            >
              {running ? (
                <><span className="btn-pulse" /> Investigating</>
              ) : (
                "▶  Trigger Incident"
              )}
            </button>
          </div>

          {alerts.length > 0 && (
            <div className="sb-section">
              <div className="sb-label">Active Alert{alerts.length > 1 ? "s" : ""}</div>
              {alerts.map((a, i) => (
                <div key={i} className="alert-card">
                  <div className="alert-sev">{a.severity?.toUpperCase()}</div>
                  <div className="alert-name">{a.alert_name}</div>
                  <div className="alert-svc">on {a.service}</div>
                  <div className="alert-desc">{a.description}</div>
                </div>
              ))}
            </div>
          )}

          {groundTruth && (
            <div className="sb-section">
              <div className="sb-label">Ground Truth</div>
              <div className="truth-card">
                <div className="truth-row">
                  <span className="truth-k">scenario</span>
                  <span className="truth-v">{groundTruth.scenario}</span>
                </div>
                <div className="truth-row">
                  <span className="truth-k">root cause</span>
                  <span className="truth-v">{groundTruth.root_cause_service}</span>
                </div>
                <div className="truth-summary">{groundTruth.root_cause_summary}</div>
              </div>
            </div>
          )}

          {alerts.length === 0 && !groundTruth && (
            <div className="sb-section">
              <div className="sb-label">How It Works</div>
              <div className="sb-hint">
                The agent investigates without knowing the true root cause. It queries metrics, logs,
                deploys, and runbooks — then we grade its diagnosis against the hidden answer.
              </div>
            </div>
          )}
        </aside>

        {/* ── MAIN ── */}
        <main className="main">
          <div className="feed" ref={feedRef}>
            <div className="feed-bar">
              <span className="feed-bar-title">Agent Trace</span>
              {running && <span className="feed-live-dot">● LIVE</span>}
              {!running && events.length > 0 && (
                <span className="feed-count">{events.length} events</span>
              )}
            </div>

            {events.length === 0 && !running && (
              <div className="feed-empty">
                <div className="empty-glyph">◎</div>
                <div className="empty-head">No active incident</div>
                <div className="empty-body">
                  Trigger an incident to watch the agent investigate in real time.
                  Best demos: <em>db_cascade</em> and <em>false_alarm</em>.
                </div>
              </div>
            )}

            <div className="ev-list">
              {events.map((ev, i) => (
                <EventRow key={i} ev={ev} />
              ))}
              {running && <div className="ev-cursor">▋</div>}
            </div>
          </div>

          {finalEvents.length > 0 && (
            <div className="conclusion">
              <div className="conc-bar">
                <span className="conc-bar-title">
                  {finalEvents.length > 1 ? `Conclusions (${finalEvents.length} agents)` : "Conclusion"}
                </span>
                {matched !== null && (
                  <span className={`verdict ${matched ? "v-ok" : "v-miss"}`}>
                    {matched ? "✓ CORRECT" : "✗ MISSED ROOT CAUSE"}
                  </span>
                )}
              </div>
              {finalEvents.map((fe, i) => (
                <div key={i} className="conc-body">
                  {finalEvents.length > 1 && (
                    <div className={`conc-agent-label inc-${i}`}>
                      Agent {i + 1}
                    </div>
                  )}
                  <pre className="conc-text">{fe.text.trim()}</pre>
                </div>
              ))}
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
