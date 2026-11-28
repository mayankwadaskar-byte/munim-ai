"""Client-comms agent (WhatsApp with the owner, reminders to suppliers) and the
Notice-handler agent (drafts replies to GST department notices)."""
from __future__ import annotations

import json
import re
from typing import Literal, Optional

from pydantic import BaseModel

import gst
import llm
from state import S, event, lock, whatsapp

VOICE = """You are Munim, the accountant at an AI-run accounting firm, writing to a small shop owner in
Pune on WhatsApp. Write in friendly Hinglish (Hindi in Roman script mixed with English, as Pune
shopkeepers text). Short lines, no jargon unless explained, use ₹ amounts, at most 2 emojis.
Never invent numbers: use only the figures given to you."""


def _inr(x: float) -> str:
    return f"{gst.inr(x)}"


def monthly_summary():
    r = S["returns"]["summary"]
    open_q = [x for x in S["reviews"] if x["status"] == "open" and x["type"] == "Unexplained credit"]
    facts = {
        "month": "November 2026", "output_gst": r["output_tax"], "itc": r["itc"], "cash_payable": r["cash_payable"],
        "itc_found_from_missing_bills": r["itc_found"], "itc_at_risk_supplier_not_filed": r["itc_at_risk"],
        "gstr3b_due": r["due_gstr3b"], "questions_for_owner": [q["title"] for q in open_q],
        "missing_bill_requests": [x["title"] for x in S["reviews"] if x["type"] == "Missed ITC"],
    }
    msg = llm.text(VOICE, "Write the monthly GST update for the owner using these facts. End with any question "
                   "you need answered.\n" + json.dumps(facts, ensure_ascii=False))
    if not msg:
        lines = [
            "Namaste Rajesh ji 🙏 November ka GST kaam ho gaya hai.",
            f"• Sales pe GST: {_inr(r['output_tax'])}",
            f"• Purchase ka credit (ITC): {_inr(r['itc'])}",
            f"• Aapko bharna hai: *{_inr(r['cash_payable'])}* (last date {'-'.join(reversed(r['due_gstr3b'].split('-')))})",
        ]
        if r["itc_found"]:
            lines.append(f"✅ {_inr(r['itc_found'])} ka credit mila jo aapne bill nahi bheja tha (Bharat Logistics). "
                         "Bill ki photo bhej dijiye.")
        if r["itc_at_risk"]:
            lines.append(f"⚠️ Om Sai Traders ne apna return file nahi kiya. {_inr(r['itc_at_risk'])} ka credit atka hai. "
                         "Hum unhe reminder bhej rahe hain.")
        for q in open_q:
            amt = re.search(r"₹[\d,]+", q["title"]).group(0)
            lines.append(f"❓ 13 Nov ko RAHUL S se {amt} UPI aaya. Ye kya tha: sale, loan, ya aapka apna paisa?")
        msg = "\n".join(lines)
    whatsapp("munim", msg)
    event("Client comms", "Sent monthly summary + questions to owner on WhatsApp", "good")


def supplier_reminders():
    for m in S["recon"]["missing_in_2b"]:
        text = (f"Dear {m['supplier']}, your invoice {m['invoice_no']} to Sharma Electronics "
                f"(GSTIN {S['client']['gstin']}) is not yet in our GSTR-2B. Please file your GSTR-1 before "
                f"11-Dec so we can claim {gst.inr(m['itc'])} ITC. Thanks, Munim (on behalf of Sharma Electronics)")
        with lock:
            S["outbox"].append({"to": m["supplier"], "channel": "WhatsApp", "text": text, "status": "sent"})
        event("Client comms", f"Reminder sent to {m['supplier']} to upload invoice {m['invoice_no']}")
    for m in S["recon"]["mismatch"]:
        text = (f"Dear {m['supplier']}, invoice {m['invoice_no']} shows taxable {gst.inr(m['books_taxable'])} but your "
                f"GSTR-1 reported {gst.inr(m['portal_taxable'])}. Please amend in your next GSTR-1.")
        with lock:
            S["outbox"].append({"to": m["supplier"], "channel": "Email", "text": text, "status": "sent"})
        event("Client comms", f"Asked {m['supplier']} to amend invoice {m['invoice_no']} in GSTR-1")


class OwnerReply(BaseModel):
    reply: str
    unexplained_credit_is: Optional[Literal["loan", "capital", "sale"]] = None
    sent_missing_bill: bool = False


def handle_owner_message(text: str) -> dict:
    whatsapp("client", text)
    open_credit = next((r for r in S["reviews"] if r["type"] == "Unexplained credit" and r["status"] == "open"), None)
    ctx = {
        "open_question": open_credit["title"] if open_credit else None,
        "summary": (S["returns"] or {}).get("summary"),
        "open_reviews": [r["title"] for r in S["reviews"] if r["status"] == "open"],
    }
    parsed = llm.parse(
        VOICE + "\nYou are replying to the owner's message. If they explain the unexplained bank credit, "
        "classify it. Reply briefly. If they ask something you can't answer from the context, say a CA will "
        "call them.",
        f"Context: {json.dumps(ctx, ensure_ascii=False, default=str)}\n\nOwner says: {text}", OwnerReply)
    if parsed is None:
        t = text.lower()
        kind = None
        if re.search(r"loan|udhar|udhaar|brother|bhai|friend|dost|wapas", t):
            kind = "loan"
        elif re.search(r"capital|mera paisa|apna paisa|my money|own money|personal", t):
            kind = "capital"
        elif re.search(r"sale|bech|becha|customer|grahak", t):
            kind = "sale"
        replies = {
            "loan": "Samajh gaya 👍 Rahul ji ka ₹25,000 unsecured loan ke roop me book kar diya. Isme GST nahi lagega. "
                    "Agar interest dena hai toh bata dijiye.",
            "capital": "Theek hai, isko aapka capital introduction maan ke book kar diya. GST nahi lagega.",
            "sale": "Ok, isko sale maan ke ₹3,814 GST jod diya hai. Agli baar bill zaroor banaiye 🙏",
        }
        if kind and not open_credit:
            reply = "Ye pehle hi note kar liya hai 👍 Kuch aur ho toh bataiye."
        else:
            reply = replies.get(kind, "Dhanyavaad! Hamare CA aapko thodi der me call karenge.")
        parsed = OwnerReply(reply=reply, unexplained_credit_is=kind if open_credit else None)
    whatsapp("munim", parsed.reply)
    resolved = None
    if open_credit and parsed.unexplained_credit_is:
        with lock:
            S["decisions"][open_credit["key"]] = parsed.unexplained_credit_is
        resolved = open_credit["key"]
        event("Client comms", f"Owner explained bank credit: classified as {parsed.unexplained_credit_is}. Review closed.", "good")
    return {"resolved": resolved}


# ---------------- Notice handler ----------------

def handle_notice(text: str):
    ref = re.search(r"Reference No:\s*(\S+)", text)
    period = re.search(r"Tax Period:\s*(\w+ \d{4})", text)
    amt = re.search(r"Short payment of tax\s*:\s*Rs\s*([\d,]+)", text)
    notice = {"form": "GST ASMT-10", "ref": ref.group(1) if ref else "?",
              "period": period.group(1) if period else "?",
              "amount": float(amt.group(1).replace(",", "")) if amt else 0, "text": text}

    hist = S["history"].get("2026-08", {})
    cns = [c for c in hist.get("credit_notes", []) if abs(c["tax"] - notice["amount"]) < 1]
    if cns:
        cn = cns[0]
        notice["finding"] = (f"The difference equals credit note {cn['no']} ({gst.inr(cn['tax'])} tax), which was set off in "
                             f"August GSTR-3B but reported in GSTR-1 only in {cn['reported_in_gstr1']}. Timing difference, no tax short paid.")
    else:
        notice["finding"] = "No reconciling item found in our records. Needs CA investigation."
    event("Notice handler", f"Read {notice['form']} for {notice['period']}: {gst.inr(notice['amount'])} alleged short payment", "warn")
    event("Notice handler", notice["finding"], "good" if cns else "warn")

    draft = llm.text(
        "You are a GST practitioner drafting a formal reply in FORM GST ASMT-11 to a scrutiny notice. "
        "Be precise and courteous, cite the rule, list annexures. Use only the facts provided.",
        json.dumps({"notice": text, "our_finding": notice["finding"], "credit_notes": cns,
                    "taxpayer": S["client"]}, ensure_ascii=False), effort="medium")
    if not draft and cns:
        cn = cns[0]
        draft = f"""FORM GST ASMT-11  [See rule 99(2)]
Reply to notice {notice['ref']} for {notice['period']}
GSTIN: {S['client']['gstin']}  -  {S['client']['name']}

Respected Sir/Madam,

With reference to the above notice intimating a difference of Rs {notice['amount']:,.0f} between output tax
in GSTR-1 and GSTR-3B for {notice['period']}, we submit:

1. On {cn['date']} we issued credit note {cn['no']} to {cn['customer']} (GSTIN {cn['customer_gstin']})
   for {cn['reason'].lower()}: taxable value Rs {cn['taxable']:,.0f}, tax Rs {cn['tax']:,.0f}.
2. The credit note was adjusted in GSTR-3B for {notice['period']}, but was reported in GSTR-1 only in
   {cn['reported_in_gstr1']}.
3. The difference is therefore a timing difference in reporting. No tax has been short-paid, and the
   recipient has reversed the corresponding ITC.

We request that the proceedings be dropped.

Annexures: (A) Copy of credit note {cn['no']}; (B) GSTR-1 Sept 2026, Table 9B; (C) Recipient's confirmation.

For {S['client']['name']}
Authorised Signatory"""
    notice["draft"] = draft or "Could not draft automatically. Assigned to CA."
    with lock:
        S["notice"] = notice
    event("Notice handler", "Drafted ASMT-11 reply. Sent to CA for sign-off.", "info")
