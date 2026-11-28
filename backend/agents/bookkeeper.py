"""Intake + Bookkeeper agents.

Intake: classifies whatever the client dumped on WhatsApp.
Bookkeeper: reads each bill into structured fields, validates GSTIN, categorises the
expense, decides ITC eligibility, removes duplicates and posts journal entries.

Claude does the reading/categorising; the legal rules (blocked credit, GSTIN
checksum, intra/inter-state tax type) are enforced in code afterwards so the model
can never talk us into an illegal claim.
"""
from __future__ import annotations

import re
from typing import Literal, Optional

from pydantic import BaseModel, Field

import gst
import llm
from state import S, event, lock, next_id

Category = Literal[
    "Purchase - Stock in Trade", "Rent", "Professional Fees", "Freight & Logistics",
    "Telephone & Internet", "Repairs & Maintenance", "Capital Asset", "Office Supplies",
    "Food & Beverages", "Personal Expense", "Motor Vehicle", "Club & Membership", "Other",
]


class LineItem(BaseModel):
    description: str
    hsn: Optional[str] = None
    qty: float
    rate: float
    amount: float


class InvoiceExtraction(BaseModel):
    doc_type: Literal["tax_invoice", "bill_of_supply", "receipt", "not_an_invoice"]
    supplier_name: str
    supplier_gstin: Optional[str] = Field(None, description="Exactly as printed, even if it looks wrong")
    buyer_gstin: Optional[str] = None
    invoice_no: str
    invoice_date: str = Field(description="DD-MM-YYYY")
    line_items: list[LineItem]
    taxable_value: float
    cgst: float
    sgst: float
    igst: float
    total: float
    category: Category
    category_reason: str
    confidence: float = Field(description="0-1: how sure you are every field is read correctly")
    notes: str = Field(description="Anything odd: blur, crop, handwriting, arithmetic that doesn't add up")


EXTRACT_SYSTEM = """You are the bookkeeper at an Indian accounting firm. You read purchase bills
that small-business clients photograph and send on WhatsApp, and you return their fields exactly.
Rules:
- Copy GSTINs character-for-character as printed. Never "fix" one; validation happens downstream.
- Amounts are in INR. Return plain numbers (no commas).
- Dates as DD-MM-YYYY.
- Pick the expense category from the client's point of view. The client is an electronics
  retailer, so electronics bought for resale are "Purchase - Stock in Trade", but a computer
  bought for the shop's own use is a "Capital Asset".
- Lower your confidence if the image is blurred, cropped, handwritten, or the arithmetic
  doesn't reconcile."""


def classify(filename: str, text: str | None) -> str:
    """Intake agent: decide what kind of document arrived."""
    name = filename.lower()
    t = (text or "").upper()
    if "ASMT" in t or "NOTICE" in name:
        return "gst_notice"
    if "GSTR" in name or "2B" in name:
        return "gstr2b"
    if "bank" in name or "statement" in name:
        return "bank_statement"
    if "sales" in name:
        return "sales_register"
    return "purchase_invoice"


# ---------- deterministic fallback reader for OCR'd text ----------

def _num(s: str) -> float:
    return float(s.replace(",", "").strip())


def _rx(pattern: str, text: str, default=None):
    m = re.search(pattern, text, re.I | re.M)
    return m.group(1).strip() if m else default


KEYWORDS = [
    (r"lunch|dinner|restaurant|hotel|food|9963", "Food & Beverages"),
    (r"rent|9972", "Rent"),
    (r"freight|logistics|transport|9965", "Freight & Logistics"),
    (r"laptop|desktop|printer|8471", "Capital Asset"),
    (r"8528|8504|8544|8516|8536|tv|charger|cable|heater|board", "Purchase - Stock in Trade"),
]


def _fallback_extract(text: str) -> InvoiceExtraction:
    lines = []
    for m in re.finditer(r"^\s*(.+?)\s+HSN\s+(\d+)\s+([\d.]+)\s*x\s*([\d,.]+)\s*=\s*([\d,.]+)", text, re.M):
        lines.append(LineItem(description=m.group(1).strip(), hsn=m.group(2), qty=_num(m.group(3)),
                              rate=_num(m.group(4)), amount=_num(m.group(5))))
    gstins = re.findall(r"GSTIN:\s*([0-9A-Z]{15})", text)
    first_line = next((l for l in text.splitlines() if l.strip() and not l.startswith("[")), "Unknown")
    blob = text.lower()
    category = next((c for pat, c in KEYWORDS if re.search(pat, blob)), "Other")
    conf = 0.72 if "blurry" in blob or "cropped" in blob else 0.95
    return InvoiceExtraction(
        doc_type="tax_invoice",
        supplier_name=first_line.strip().title(),
        supplier_gstin=gstins[0] if gstins else None,
        buyer_gstin=gstins[1] if len(gstins) > 1 else None,
        invoice_no=_rx(r"Inv No:\s*(\S+)", text, "UNKNOWN"),
        invoice_date=(_rx(r"Date:\s*([\d/-]+)", text, "") or "").replace("/", "-"),
        line_items=lines,
        taxable_value=_num(_rx(r"Taxable Value\s*:\s*([\d,.]+)", text, "0")),
        cgst=_num(_rx(r"CGST[^:]*:\s*([\d,.]+)", text, "0")),
        sgst=_num(_rx(r"SGST[^:]*:\s*([\d,.]+)", text, "0")),
        igst=_num(_rx(r"IGST[^:]*:\s*([\d,.]+)", text, "0")),
        total=_num(_rx(r"GRAND TOTAL\s*:\s*([\d,.]+)", text, "0")),
        category=category,
        category_reason="keyword/HSN rule match",
        confidence=conf,
        notes="photo blurred/cropped" if conf < 0.9 else "",
    )


def extract(doc: dict) -> tuple[InvoiceExtraction | None, str]:
    """Returns (extraction, engine)."""
    content: list = []
    if doc.get("blob_block"):
        content.append(doc["blob_block"])
    if doc.get("text"):
        content.append({"type": "text", "text": f"OCR text of the bill:\n{doc['text']}"})
    content.append({"type": "text", "text": "Extract this purchase bill."})
    out = llm.parse(EXTRACT_SYSTEM, content, InvoiceExtraction)
    if out is not None:
        return out, "claude"
    if doc.get("text"):
        return _fallback_extract(doc["text"]), "rules"
    return None, "none"


def _norm_inv(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


def book_invoice(doc: dict) -> dict | None:
    ex, engine = extract(doc)
    if ex is None:
        event("Bookkeeper", f"Could not read {doc['filename']} - routed to CA for manual entry", "warn")
        return None

    client_state = S["client"]["state"]
    flags: list[str] = []
    ok, why = gst.validate_gstin(ex.supplier_gstin)
    if not ok:
        flags.append(f"gstin_invalid: {why}")
    if ex.buyer_gstin and ex.buyer_gstin != S["client"]["gstin"]:
        flags.append("buyer_gstin_mismatch")

    sup_state = (ex.supplier_gstin or "")[:2]
    if ok and sup_state == client_state and ex.igst > 0:
        flags.append("igst_on_intra_state")
    if ok and sup_state != client_state and (ex.cgst or ex.sgst):
        flags.append("cgst_sgst_on_inter_state")
    calc = gst.round2(ex.taxable_value + ex.cgst + ex.sgst + ex.igst)
    if abs(calc - ex.total) > 1:
        flags.append(f"arithmetic: computed {calc} vs printed {ex.total}")

    itc_eligible, itc_reason = True, "Eligible u/s 16"
    if ex.category in gst.BLOCKED_CATEGORIES:
        itc_eligible, itc_reason = False, gst.BLOCKED_CATEGORIES[ex.category]

    rec = {
        "id": next_id("P", "purchases"),
        "doc_id": doc["id"],
        "filename": doc["filename"],
        "supplier": ex.supplier_name,
        "gstin": (ex.supplier_gstin or "").upper(),
        "gstin_valid": ok,
        "invoice_no": ex.invoice_no,
        "inv_key": _norm_inv(ex.invoice_no),
        "date": ex.invoice_date,
        "lines": [l.model_dump() for l in ex.line_items],
        "hsn": ex.line_items[0].hsn if ex.line_items else None,
        "taxable": ex.taxable_value, "cgst": ex.cgst, "sgst": ex.sgst, "igst": ex.igst, "total": ex.total,
        "category": ex.category,
        "category_reason": ex.category_reason,
        "itc_eligible": itc_eligible,
        "itc_reason": itc_reason,
        "confidence": round(ex.confidence, 2),
        "notes": ex.notes,
        "flags": flags,
        "status": "booked",
        "engine": engine,
    }

    # duplicate detection: same supplier + same invoice number already booked
    for p in S["purchases"]:
        if p["status"] == "booked" and p["inv_key"] == rec["inv_key"] and p["gstin"] == rec["gstin"]:
            rec["status"] = "duplicate"
            rec["duplicate_of"] = p["id"]
            event("Bookkeeper", f"{doc['filename']} is a duplicate of {p['invoice_no']} ({p['supplier']}) - not booked twice", "good")
            break

    with lock:
        S["purchases"].append(rec)
    if rec["status"] == "booked":
        tax = ex.cgst + ex.sgst + ex.igst
        msg = f"Booked {ex.supplier_name} #{ex.invoice_no}: {gst.inr(ex.taxable_value)} + {gst.inr(tax)} GST -> {ex.category}"
        if not itc_eligible:
            msg += f" (ITC blocked: {itc_reason.split(':')[0]})"
        event("Bookkeeper", msg, "warn" if flags or not itc_eligible else "info", engine=engine)
        post_journal(rec)
    return rec


def post_journal(p: dict):
    tax = p["cgst"] + p["sgst"] + p["igst"]
    entries = [{"account": p["category"], "dr": p["taxable"] + (0 if p["itc_eligible"] else tax)}]
    if p["itc_eligible"]:
        for k in ("cgst", "sgst", "igst"):
            if p[k]:
                entries.append({"account": f"Input {k.upper()}", "dr": p[k]})
    entries.append({"account": f"Creditor: {p['supplier']}", "cr": p["total"]})
    with lock:
        S["journal"].append({"date": p["date"], "ref": p["invoice_no"], "narration": f"Purchase from {p['supplier']}",
                             "entries": entries})
