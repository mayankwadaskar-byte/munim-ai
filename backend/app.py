"""Munim AI: HTTP API + static dashboard.

Run:  uvicorn app:app --app-dir backend --port 8000
"""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import llm
import pipeline
import state
from agents import comms

app = FastAPI(title="Munim AI - the AI-run accounting firm")
FRONTEND = Path(__file__).resolve().parents[1] / "frontend"


def _public_state():
    s = state.snapshot()
    for d in s["documents"]:
        d.pop("blob_block", None)
        d["text"] = (d.get("text") or "")[:4000]
    s["llm_mode"] = s.get("llm_mode") or llm.mode()
    return s


@app.get("/api/state")
def get_state():
    return _public_state()


@app.post("/api/run")
def run():
    if state.S["pipeline"]["status"] in ("done", "error"):
        state.reset()
    if not pipeline.start_async():
        raise HTTPException(409, "already running")
    return {"ok": True}


@app.post("/api/reset")
def reset():
    if state.S["pipeline"]["status"] == "running":
        raise HTTPException(409, "pipeline running")
    state.reset()
    return {"ok": True}


class Decision(BaseModel):
    key: str
    option: str


@app.post("/api/decide")
def decide(d: Decision):
    try:
        pipeline.decide(d.key, d.option)
    except KeyError:
        raise HTTPException(404, "unknown review")
    except ValueError:
        raise HTTPException(400, "invalid option")
    return {"ok": True}


class Chat(BaseModel):
    text: str


@app.post("/api/chat")
def chat(c: Chat):
    if not c.text.strip():
        raise HTTPException(400, "empty")
    out = comms.handle_owner_message(c.text.strip())
    if state.S["recon"] is not None:
        pipeline.recompute()
    return out


@app.post("/api/upload")
async def upload(file: UploadFile = File(...)):
    data = await file.read()
    if len(data) > 10 * 1024 * 1024:
        raise HTTPException(413, "max 10MB")
    doc = pipeline.ingest_upload(file.filename or "upload", data)
    return {"ok": True, "doc": doc["id"]}


@app.post("/api/file")
def file_returns():
    try:
        return pipeline.file_returns()
    except RuntimeError as e:
        raise HTTPException(400, str(e))


@app.get("/api/export/{name}")
def export(name: str):
    r = state.S.get("returns")
    if not r or name not in ("gstr1", "gstr3b"):
        raise HTTPException(404)
    return Response(json.dumps(r[name], indent=2), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{name}_{state.S["client"]["period"]}.json"'})


@app.get("/")
def index():
    return FileResponse(FRONTEND / "index.html")


app.mount("/static", StaticFiles(directory=FRONTEND), name="static")
