"""Orchestrator: runs the firm's monthly close for one client, step by step."""
from __future__ import annotations

import json
import os
import random
import threading
import time

import gst
import llm
from agents import bookkeeper, comms, compliance, reconciler, supervisor
from state import SEED, S, event, lock, next_id, whatsapp

DELAY = float(os.environ.get("MUNIM_DEMO_DELAY", "0.7"))  # pacing so the audience can follow


def _pause(mult=1.0):
    if DELAY:
        time.sleep(DELAY * mult)


def _step(name):
    with lock:
        if S["pipeline"]["step"]:
            S["pipeline"]["steps_done"].append(S["pipeline"]["step"])
        S["pipeline"]["step"] = name


def add_document(filename: str, text: str | None = None, blob_block: dict | None = None, source="whatsapp"):
    kind = bookkeeper.classify(filename, text)
    doc = {"id": next_id("D", "documents"), "filename": filename, "kind": kind, "source": source,
           "text": text, "blob_block": blob_block}
    with lock:
        S["documents"].append(doc)
    return doc


def recompute():
    """Re-derive reconciliation, review queue and returns from current books + decisions.
    Runs silently: the activity feed only shows what changed, not the re-derivation."""
    _quiet(reconciler.reconcile_2b)
    unexplained = _quiet(reconciler.reconcile_bank)
    supervisor.build_reviews(unexplained)
    compliance.build_returns()


def ingest_upload(filename: str, data: bytes):
    """A new document arrives after the close (e.g. the missing Bharat Logistics bill)."""
    text = data.decode("utf-8", "ignore") if filename.lower().endswith(".txt") else None
    block = None if text else llm.file_block(filename, data)
    whatsapp("client", "", attachments=[filename])
    doc = add_document(filename, text, block)
    event("Intake", f"New document from client: {filename} ({doc['kind'].replace('_', ' ')})")
    if doc["kind"] == "purchase_invoice":
        rec = bookkeeper.book_invoice(doc)
        if rec is None and not text:
            whatsapp("munim", "Photo mil gayi 👍 Hamare CA isko check karke book kar denge.")
        elif rec and rec["status"] == "duplicate":
            whatsapp("munim", f"Ye {rec['supplier']} wala bill pehle hi mil gaya tha 👍 Dobara book nahi kiya.")
        elif rec and rec["status"] == "booked":
            whatsapp("munim", f"Mil gaya! {rec['supplier']} ka bill book ho gaya. "
                              f"{gst.inr(rec['cgst'] + rec['sgst'] + rec['igst'])} ka credit pakka 👍")
    if S["recon"] is not None:
        recompute()
    return doc


def _quiet(fn):
    n = len(S["events"])
    out = fn()
    with lock:
        del S["events"][n:]
    return out


def run_month():
    try:
        with lock:
            S["pipeline"]["status"] = "running"
            S["llm_mode"] = llm.mode()
        event("Supervisor", f"Starting November close for {S['client']['name']} "
              f"(agents running on {'Claude' if S['llm_mode']=='claude' else 'offline rules engine'})", "info")

        # 1. Intake: the client's WhatsApp dump
        _step("intake")
        files = sorted((SEED / "inbox").glob("*.txt"))
        whatsapp("client", "Bhai November ke bills 🙏", attachments=[f.name.replace(".txt", ".jpg") for f in files])
        whatsapp("client", "Bank statement bhi", attachments=["HDFC_Nov_2026.pdf"])
        _pause()
        for f in files:
            add_document(f.name.replace(".txt", ".jpg"), f.read_text())
        for name in ("sales_register.csv", "bank_statement_hdfc_nov.csv", "notice_asmt10.txt"):
            add_document(name, (SEED / name).read_text(), source="email" if "notice" in name else "whatsapp")
        kinds = {}
        for d in S["documents"]:
            kinds[d["kind"]] = kinds.get(d["kind"], 0) + 1
        event("Intake", f"Received {len(S['documents'])} documents: " + ", ".join(f"{v} {k.replace('_', ' ')}" for k, v in kinds.items()))
        _pause()

        # 2. Bookkeeping
        _step("bookkeeping")
        for d in [d for d in S["documents"] if d["kind"] == "purchase_invoice"]:
            bookkeeper.book_invoice(d)
            _pause(0.5 + random.random() * 0.4)
        bad = [p for p in S["purchases"] if not p["gstin_valid"]]
        for p in bad:
            event("Bookkeeper", f"GSTIN {p['gstin']} on {p['supplier']} bill fails checksum", "warn")
        reconciler.load_sales(SEED / "sales_register.csv")
        _pause()

        # 3. Reconciliation
        _step("reconciliation")
        reconciler.load_2b(json.loads((SEED / "gstr2b_112026.json").read_text()))
        _pause()
        rec = reconciler.reconcile_2b()
        with lock:
            S["itc_recovered"] = rec["summary"]["itc_found"]
        _pause()
        reconciler.load_bank(SEED / "bank_statement_hdfc_nov.csv")
        unexplained = reconciler.reconcile_bank()
        _pause()

        # 4. Notice
        _step("notices")
        notice_doc = next(d for d in S["documents"] if d["kind"] == "gst_notice")
        comms.handle_notice(notice_doc["text"])
        _pause()

        # 5. Supervisor routing
        _step("review")
        supervisor.auto_resolutions()
        items = supervisor.build_reviews(unexplained)
        event("Supervisor", f"{len(items)} items need a CA's judgment, everything else was settled automatically", "warn")
        _pause()

        # 6. Returns
        _step("returns")
        ret = compliance.build_returns()
        s = ret["summary"]
        event("Compliance", f"GSTR-1 ready: {len(ret['gstr1']['b2b'])} B2B customers, {gst.inr(s['outward_taxable'])} outward taxable")
        event("Compliance", f"GSTR-3B draft: output {gst.inr(s['output_tax'])} - ITC {gst.inr(s['itc'])} = cash {gst.inr(s['cash_payable'])}. "
              f"Due {s['due_gstr3b']} ({s['days_to_due']} days)", "good")
        _pause()

        # 7. Client comms
        _step("comms")
        comms.supplier_reminders()
        comms.monthly_summary()
        _step(None)
        with lock:
            S["pipeline"]["status"] = "done"
        event("Supervisor", "Monthly close complete. Waiting on CA sign-off.", "good")
    except Exception as e:  # noqa: BLE001
        with lock:
            S["pipeline"]["status"] = "error"
        event("Supervisor", f"Pipeline error: {e!r}", "error")
        raise


def start_async():
    if S["pipeline"]["status"] == "running":
        return False
    threading.Thread(target=run_month, daemon=True).start()
    return True


def decide(key: str, option: str, by: str = "CA"):
    r = next((r for r in S["reviews"] if r["key"] == key), None)
    if not r:
        raise KeyError(key)
    if option not in {o["key"] for o in r["options"]}:
        raise ValueError(option)
    with lock:
        S["decisions"][key] = option
    label = next(o["label"] for o in r["options"] if o["key"] == option)
    event("CA" if by == "CA" else by, f"{r['type']}: {label}", "good")
    if r["type"] == "Notice reply" and option == "send":
        with lock:
            S["outbox"].append({"to": "GST Dept, Ward 14 Pune", "channel": "GST portal (ASMT-11)",
                                "text": S["notice"]["draft"], "status": "filed"})
        event("Notice handler", "ASMT-11 reply filed on GST portal", "good")
    recompute()


def file_returns():
    ret = S["returns"]
    if not ret["summary"]["ready_to_file"]:
        raise RuntimeError(f"{ret['summary']['pending_reviews']} reviews still open")
    arn = f"AA27{S['client']['period'].replace('-', '')[2:]}{random.randint(10**6, 10**7 - 1)}"
    cash = ret["summary"]["cash_payable"]
    with lock:
        S["filed"] = {"arn": arn, "at": time.strftime("%d-%m-%Y %H:%M"), "cash_paid": cash,
                      "challan": f"CPIN 2611{random.randint(10**9, 10**10 - 1)}"}
    event("Compliance", f"GSTR-1 and GSTR-3B filed (mock portal). ARN {arn}", "good")
    whatsapp("munim", f"✅ November GST return file ho gaya!\nARN: {arn}\nTax paid: {gst.inr(cash)}\n"
                      "Acknowledgement PDF attached. Agle mahine 5 tareekh tak bills bhej dijiyega 🙏",
             attachments=[f"GSTR3B_Nov2026_{arn}.pdf"])
    return S["filed"]
