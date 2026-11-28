# Munim AI — notes for Claude

Hackathon project: an AI-run accounting firm for small Indian businesses (GST bookkeeping,
2B reconciliation, GSTR-1/3B, notice replies, WhatsApp client comms). See README.md.

## Owner preferences
- **Next deployment target: Vercel** (owner's choice). Render (`render.yaml`, live at
  https://munim-ai-b08p.onrender.com) was used for the first deploy only.
- Owner is a hackathon builder; keep explanations short and actionable.

## Before deploying to Vercel — required changes
Vercel runs Python as stateless serverless functions, so the current backend will NOT work as-is:
- `backend/state.py` keeps firm state in process memory → lost between requests. Move it to a
  store (Vercel KV/Upstash Redis or Postgres/Neon), or keep state client-side.
- `pipeline.start_async()` runs the monthly close in a background thread → killed when the
  request returns. Run steps per request (e.g. `/api/run/step`) driven by the frontend poller,
  or run the whole close synchronously within one request (`MUNIM_DEMO_DELAY=0`).
- Add `vercel.json` + an `api/index.py` entrypoint exporting the FastAPI `app`; serve
  `frontend/` as static files.
- Set `ANTHROPIC_API_KEY` in Vercel project env vars.

## Working on this repo
- Run: `./run.sh` → http://localhost:8000 · Offline: `MUNIM_OFFLINE=1`
- Tests: `MUNIM_OFFLINE=1 MUNIM_DEMO_DELAY=0 python -m pytest -q` (expected cash payable after full flow: ₹41,640)
- Rule: Claude reads/writes text; GST law and money math stay deterministic in `backend/gst.py` and agents.
