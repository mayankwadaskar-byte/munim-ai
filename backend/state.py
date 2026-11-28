"""In-memory firm state for one client-month. JSON-serialisable so the UI can poll it.

A real deployment would persist this per client in Postgres; for the hackathon a
single process-wide dict guarded by a lock is plenty.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / "data" / "seed"

lock = threading.RLock()
S: dict = {}


def reset():
    seed = json.loads((SEED / "client.json").read_text())
    with lock:
        S.clear()
        S.update({
            "client": seed["client"],
            "history": seed["history"],
            "documents": [],
            "purchases": [],
            "sales": [],
            "bank": [],
            "gstr2b": None,
            "recon": None,
            "reviews": [],
            "decisions": {},       # review key -> chosen option (survives recompute)
            "messages": [],        # WhatsApp thread with the owner
            "outbox": [],          # messages to suppliers / department
            "journal": [],
            "returns": None,
            "notice": None,
            "events": [],
            "pipeline": {"status": "idle", "step": None, "steps_done": []},
            "filed": None,
            "llm_mode": None,
            "itc_recovered": 0.0,  # ITC found in 2B for bills the client never sent (firm value KPI)
        })


def event(agent: str, text: str, level: str = "info", **extra):
    with lock:
        S["events"].append({"ts": time.time(), "agent": agent, "text": text, "level": level, **extra})


def whatsapp(sender: str, text: str, attachments: list | None = None):
    with lock:
        S["messages"].append({"ts": time.time(), "from": sender, "text": text, "attachments": attachments or []})


def next_id(prefix: str, coll: str) -> str:
    return f"{prefix}{len(S[coll]) + 1:03d}"


def snapshot() -> dict:
    with lock:
        return json.loads(json.dumps(S, default=str))


reset()
