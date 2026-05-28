# MCPOps Frontend

React + Vite dashboard for the MCPOps agent. Watches incidents stream in
live via Server-Sent Events from the FastAPI backend.

## Run

```bash
npm install
npm run dev
```

Open http://localhost:5173

The backend must be running first:
```bash
# from the project root
uvicorn backend.server:app --reload --port 8000
```

Vite proxies `/api/*` to the backend (port 8000), so there's no CORS setup
needed — see vite.config.js.

## Structure

```
src/
  main.jsx            entry point
  App.jsx             main UI
  useIncidentRun.js   hook: runs an incident, parses the SSE stream
  components.jsx      activity-feed row components
  index.css           styles (terminal/SRE aesthetic)
```
