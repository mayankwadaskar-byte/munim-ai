"""Reconciler agent: books vs GSTR-2B, and bank vs books.

Pure code. This is where money is found or lost, so every rule here is explicit.
"""
from __future__ import annotations

import csv
import re

import gst
from state import S, event, lock


def _norm(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


def _tokens(s: str) -> set[str]:
    stop = {"PVT", "LTD", "THE", "AND", "NEFT", "RTGS", "IMPS", "UPI", "CR", "CARD", "RETAIL"}
    return {t for t in re.findall(r"[A-Z]{3,}", (s or "").upper()) if t not in stop}


def load_sales(path):
    rows = []
    with open(path) as f:
        for i, r in enumerate(csv.DictReader(f), 1):
            taxable = float(r["taxable_value"]); rate = float(r["gst_rate"])
            ctin = r["customer_gstin"].strip()
            pos = ctin[:2] if ctin else S["client"]["state"]
            inter = pos != S["client"]["state"]
            tax = gst.round2(taxable * rate / 100)
            rows.append({
                "id": f"S{i:03d}", "invoice_no": r["invoice_no"], "date": r["date"], "customer": r["customer"],
                "gstin": ctin, "pos": pos, "hsn": r["hsn"], "rate": rate, "taxable": taxable,
                "igst": tax if inter else 0, "cgst": 0 if inter else gst.round2(tax / 2),
                "sgst": 0 if inter else gst.round2(tax / 2), "total": gst.round2(taxable + tax),
                "type": "B2B" if ctin else "B2CS", "source": "sales_register",
            })
    with lock:
        S["sales"] = rows
    b2b = sum(1 for r in rows if r["type"] == "B2B")
    event("Bookkeeper", f"Loaded sales register: {b2b} B2B invoices + {len(rows)-b2b} counter-sale summaries, "
          f"{gst.inr(sum(r['taxable'] for r in rows))} taxable")


def load_2b(data: dict):
    flat = []
    for sup in data["docdata"]["b2b"]:
        for inv in sup["inv"]:
            flat.append({"gstin": sup["ctin"], "supplier": sup["trdnm"], "invoice_no": inv["inum"],
                         "inv_key": _norm(inv["inum"]), "date": inv["dt"], "taxable": inv["txval"],
                         "cgst": inv["camt"], "sgst": inv["samt"], "igst": inv["iamt"],
                         "total": inv["txval"] + inv["camt"] + inv["samt"] + inv["iamt"]})
    with lock:
        S["gstr2b"] = flat
    event("Reconciler", f"Pulled GSTR-2B for {S['client']['period']}: {len(flat)} supplier invoices")


def _tax(x):
    return gst.round2(x["cgst"] + x["sgst"] + x["igst"])


def reconcile_2b():
    books = [p for p in S["purchases"] if p["status"] == "booked"]
    portal = list(S["gstr2b"] or [])
    used = set()
    out = {"matched": [], "mismatch": [], "gstin_fix": [], "missing_in_2b": [], "missing_in_books": []}

    for p in books:
        hit = next((i for i, g in enumerate(portal) if i not in used and g["gstin"] == p["gstin"]
                    and g["inv_key"] == p["inv_key"]), None)
        if hit is None and not p["gstin_valid"]:
            # bill GSTIN is mistyped: look for same invoice no & amount under a different GSTIN
            hit = next((i for i, g in enumerate(portal) if i not in used and g["inv_key"] == p["inv_key"]
                        and abs(g["taxable"] - p["taxable"]) < 1), None)
            if hit is not None:
                used.add(hit)
                out["gstin_fix"].append({"purchase": p["id"], "printed": p["gstin"], "portal": portal[hit]["gstin"],
                                         "supplier": p["supplier"], "invoice_no": p["invoice_no"], "itc": _tax(p)})
                continue
        if hit is None:
            out["missing_in_2b"].append({"purchase": p["id"], "supplier": p["supplier"], "gstin": p["gstin"],
                                         "invoice_no": p["invoice_no"], "itc": _tax(p)})
            continue
        used.add(hit)
        g = portal[hit]
        if abs(_tax(g) - _tax(p)) > 1:
            out["mismatch"].append({"purchase": p["id"], "supplier": p["supplier"], "invoice_no": p["invoice_no"],
                                    "books_itc": _tax(p), "portal_itc": _tax(g), "books_taxable": p["taxable"],
                                    "portal_taxable": g["taxable"], "portal": g})
        else:
            out["matched"].append({"purchase": p["id"], "supplier": p["supplier"], "invoice_no": p["invoice_no"],
                                   "itc": _tax(p)})

    for i, g in enumerate(portal):
        if i not in used:
            out["missing_in_books"].append({**g, "itc": _tax(g)})

    out["summary"] = {
        "matched": len(out["matched"]), "mismatch": len(out["mismatch"]), "gstin_fix": len(out["gstin_fix"]),
        "missing_in_2b": len(out["missing_in_2b"]), "missing_in_books": len(out["missing_in_books"]),
        "itc_at_risk": gst.round2(sum(x["itc"] for x in out["missing_in_2b"])),
        "itc_found": gst.round2(sum(x["itc"] for x in out["missing_in_books"])),
    }
    with lock:
        S["recon"] = out
    s = out["summary"]
    event("Reconciler", f"2B match: {s['matched']} clean, {s['mismatch']} amount mismatch, "
          f"{s['gstin_fix']} GSTIN typo, {s['missing_in_2b']} supplier not filed", "info")
    if s["itc_found"]:
        event("Reconciler", f"Found {gst.inr(s['itc_found'])} ITC in GSTR-2B for bills the client never sent", "good")
    if s["itc_at_risk"]:
        event("Reconciler", f"{gst.inr(s['itc_at_risk'])} ITC at risk: supplier hasn't uploaded the invoice", "warn")
    return out


def load_bank(path):
    rows = []
    with open(path) as f:
        for i, r in enumerate(csv.DictReader(f), 1):
            rows.append({"id": f"B{i:03d}", "date": r["date"], "narration": r["narration"],
                         "debit": float(r["debit"] or 0), "credit": float(r["credit"] or 0),
                         "match": None, "category": None})
    with lock:
        S["bank"] = rows
    event("Reconciler", f"Read bank statement: {len(rows)} transactions")


BANK_RULES = [
    (r"ATM WDL", "Drawings (owner cash withdrawal)"),
    (r"MSEDCL|ELECTRICITY", "Electricity (no GST)"),
    (r"CHRG|CHARGES", "Bank charges"),
]


def reconcile_bank():
    purchases = [p for p in S["purchases"] if p["status"] == "booked"]
    sales = S["sales"]
    portal_only = (S["recon"] or {}).get("missing_in_books", [])
    unmatched = []
    for t in S["bank"]:
        t["match"], t["category"] = None, None
        amt = t["debit"] or t["credit"]
        toks = _tokens(t["narration"])
        if t["debit"]:
            cand = [p for p in purchases if abs(p["total"] - amt) < 1]
            best = next((p for p in cand if toks & _tokens(p["supplier"])), cand[0] if len(cand) == 1 else None)
            if best:
                t["match"] = {"type": "purchase", "id": best["id"], "label": f"{best['supplier']} #{best['invoice_no']}"}
                continue
            g = next((g for g in portal_only if abs(g["total"] - amt) < 1 and toks & _tokens(g["supplier"])), None)
            if g:
                t["match"] = {"type": "gstr2b_only", "id": g["invoice_no"], "label": f"{g['supplier']} #{g['invoice_no']} (bill not received)"}
                continue
        else:
            best = next((s for s in sales if s["type"] == "B2B" and abs(s["total"] - amt) < 1), None)
            if best:
                t["match"] = {"type": "sale", "id": best["id"], "label": f"{best['customer']} #{best['invoice_no']}"}
                continue
            if "CASH DEP" in t["narration"]:
                pos = next((s for s in sales if s["type"] == "B2CS" and abs(s["total"] - amt) < 1), None)
                if pos:
                    t["match"] = {"type": "sale", "id": pos["id"], "label": f"{pos['customer']} (cash)"}
                    continue
        rule = next((c for pat, c in BANK_RULES if re.search(pat, t["narration"])), None)
        if rule:
            t["category"] = rule
            continue
        unmatched.append(t)

    matched = sum(1 for t in S["bank"] if t["match"])
    event("Reconciler", f"Bank: {matched}/{len(S['bank'])} matched to invoices, "
          f"{sum(1 for t in S['bank'] if t['category'])} auto-categorised, {len(unmatched)} unexplained",
          "warn" if unmatched else "good")
    paid_sales = {t["match"]["id"] for t in S["bank"] if t["match"] and t["match"]["type"] == "sale"}
    receivable = [s for s in sales if s["type"] == "B2B" and s["id"] not in paid_sales]
    for s in receivable:
        event("Reconciler", f"Receivable: {s['customer']} hasn't paid {gst.inr(s['total'])} (#{s['invoice_no']})")
    return unmatched
