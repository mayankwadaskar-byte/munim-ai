"""Compliance agent: prepares GSTR-1 and GSTR-3B, computes cash payable, tracks deadlines."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime

import gst
from agents.supervisor import itc_ledger
from state import S, lock

TODAY = date(2026, 11, 28)  # demo clock; swap for date.today() in production


def _due(period: str):
    y, m = map(int, period.split("-"))
    ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
    return date(ny, nm, 11), date(ny, nm, 20)


def outward_supplies() -> list:
    rows = list(S["sales"])
    # an unexplained credit the CA classified as a sale becomes a B2CS supply (value is tax-inclusive)
    for r in S["reviews"]:
        if r["type"] == "Unexplained credit" and r["decision"] == "sale":
            gross = r["amount"]; taxable = gst.round2(gross / 1.18); tax = gst.round2(gross - taxable)
            rows.append({"id": r["key"], "invoice_no": "ADJ-" + r["key"].split(":")[1], "date": "",
                         "customer": "Unbilled sale (bank credit)", "gstin": "", "pos": S["client"]["state"],
                         "hsn": "8528", "rate": 18, "taxable": taxable, "igst": 0, "cgst": gst.round2(tax / 2),
                         "sgst": gst.round2(tax / 2), "total": gross, "type": "B2CS", "source": "adjustment"})
    return rows


def build_returns():
    sales = outward_supplies()
    period = S["client"]["period"]
    due1, due3b = _due(period)

    b2b = defaultdict(list)
    b2cs = defaultdict(lambda: {"txval": 0, "iamt": 0, "camt": 0, "samt": 0})
    hsn = defaultdict(lambda: {"txval": 0, "iamt": 0, "camt": 0, "samt": 0, "rate": 0})
    for s in sales:
        if s["type"] == "B2B":
            b2b[s["gstin"]].append({"inum": s["invoice_no"], "idt": s["date"], "val": s["total"], "pos": s["pos"],
                                    "rt": s["rate"], "txval": s["taxable"], "iamt": s["igst"],
                                    "camt": s["cgst"], "samt": s["sgst"]})
        else:
            k = (s["pos"], s["rate"])
            for a, b in (("txval", "taxable"), ("iamt", "igst"), ("camt", "cgst"), ("samt", "sgst")):
                b2cs[k][a] = gst.round2(b2cs[k][a] + s[b])
        h = hsn[s["hsn"]]
        h["rate"] = s["rate"]
        for a, b in (("txval", "taxable"), ("iamt", "igst"), ("camt", "cgst"), ("samt", "sgst")):
            h[a] = gst.round2(h[a] + s[b])

    gstr1 = {
        "gstin": S["client"]["gstin"], "fp": period[5:] + period[:4], "due": due1.isoformat(),
        "b2b": [{"ctin": k, "inv": v} for k, v in b2b.items()],
        "b2cs": [{"pos": k[0], "rt": k[1], **v} for k, v in b2cs.items()],
        "hsn": [{"hsn_sc": k, **v} for k, v in sorted(hsn.items())],
    }

    out = {k: gst.round2(sum(s[k] for s in sales)) for k in ("igst", "cgst", "sgst")}
    out_txval = gst.round2(sum(s["taxable"] for s in sales))

    ledger = itc_ledger()
    avail = {"igst": 0, "cgst": 0, "sgst": 0}
    blocked = {"igst": 0, "cgst": 0, "sgst": 0}
    itc_pending = 0.0
    for r in ledger:
        if not r["in_2b"]:
            continue
        if r["pending"]:
            # conservative: nothing a CA hasn't signed off goes into the return
            if r["claim"]:
                itc_pending = gst.round2(itc_pending + sum(r["available"].values()))
            continue
        if r["claim"] or r["blocked"]:
            for k in avail:
                avail[k] = gst.round2(avail[k] + r["available"][k])
        if r["blocked"]:
            for k in blocked:
                blocked[k] = gst.round2(blocked[k] + r["available"][k])
    net_itc = {k: gst.round2(avail[k] - blocked[k]) for k in avail}
    setoff = gst.set_off(out, net_itc)

    pending = [r for r in S["reviews"] if r["status"] == "open" and r["type"] != "Notice reply"]
    days_late = (TODAY - due3b).days
    gstr3b = {
        "gstin": S["client"]["gstin"], "ret_period": period[5:] + period[:4], "due": due3b.isoformat(),
        "sup_details": {"osup_det": {"txval": out_txval, **{f"{k[0]}amt": v for k, v in out.items()}}},
        "itc_elg": {
            "itc_avl_4A5": {f"{k[0]}amt": v for k, v in avail.items()},
            "itc_rev_4B1": {f"{k[0]}amt": v for k, v in blocked.items()},
            "itc_net_4C": {f"{k[0]}amt": v for k, v in net_itc.items()},
        },
        "tax_pmt": setoff,
        "late_fee": gst.late_fee(days_late),
    }

    total_out = gst.round2(sum(out.values()))
    total_itc = gst.round2(sum(net_itc.values()))
    summary = {
        "output_tax": total_out, "itc": total_itc, "cash_payable": setoff["cash_total"],
        "itc_pending_review": itc_pending,
        "itc_carried_forward": gst.round2(sum(setoff["credit_carried_forward"].values())),
        "outward_taxable": out_txval,
        "due_gstr1": due1.isoformat(), "due_gstr3b": due3b.isoformat(),
        "days_to_due": (due3b - TODAY).days, "pending_reviews": len(pending),
        "ready_to_file": not pending,
        "itc_found": (S["recon"] or {}).get("summary", {}).get("itc_found", 0),
        "itc_at_risk": (S["recon"] or {}).get("summary", {}).get("itc_at_risk", 0),
    }
    with lock:
        S["returns"] = {"gstr1": gstr1, "gstr3b": gstr3b, "itc_ledger": ledger, "summary": summary,
                        "computed_at": datetime.now().isoformat(timespec="seconds")}
    return S["returns"]
