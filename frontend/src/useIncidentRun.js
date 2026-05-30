import { useState, useCallback } from "react";

export function useIncidentRun() {
  const [events, setEvents] = useState([]);
  const [alert, setAlert] = useState(null);
  const [groundTruth, setGroundTruth] = useState(null);
  const [running, setRunning] = useState(false);

  const run = useCallback(async (scenario) => {
    setEvents([]);
    setAlert(null);
    setGroundTruth(null);
    setRunning(true);

    try {
      const resp = await fetch("/api/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ scenario: scenario || null }),
      });

      if (!resp.ok || !resp.body) {
        throw new Error(`Backend returned ${resp.status}`);
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const chunks = buffer.split("\n\n");
        buffer = chunks.pop();

        for (const chunk of chunks) {
          if (!chunk.startsWith("data: ")) continue;
          const ev = JSON.parse(chunk.slice(6));

          if (ev.type === "alerts")       setAlert(ev.alerts);
          else if (ev.type === "ground_truth") setGroundTruth(ev);
          else if (ev.type === "done")    setRunning(false);
          else setEvents((prev) => [...prev, { ...ev, ts: Date.now() }]);
        }
      }
    } catch {
      setEvents((prev) => [
        ...prev,
        {
          type: "error",
          text: "Could not reach backend. Make sure uvicorn is running on port 8000.",
          ts: Date.now(),
        },
      ]);
    } finally {
      setRunning(false);
    }
  }, []);

  return { events, alert, groundTruth, running, run };
}

export async function fetchScenarios() {
  try {
    const r = await fetch("/api/scenarios");
    const d = await r.json();
    return d.scenarios;
  } catch {
    return [];
  }
}
