"""GST domain logic: GSTIN validation, place-of-supply, ITC eligibility and tax set-off.

Everything in this file is deterministic on purpose. LLMs read documents and draft
messages; money math and legal rules stay in plain, testable code.
"""
from __future__ import annotations

import re

STATE_CODES = {
    "01": "Jammu & Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh",
    "05": "Uttarakhand", "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh",
    "10": "Bihar", "19": "West Bengal", "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh",
    "23": "Madhya Pradesh", "24": "Gujarat", "27": "Maharashtra", "29": "Karnataka", "30": "Goa",
    "32": "Kerala", "33": "Tamil Nadu", "36": "Telangana", "37": "Andhra Pradesh",
}

_GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def gstin_checksum(first14: str) -> str:
    """Official GSTIN check-digit algorithm (mod-36 weighted sum)."""
    total = 0
    for i, ch in enumerate(first14):
        val = _CHARS.index(ch) * (2 if i % 2 else 1)
        total += val // 36 + val % 36
    return _CHARS[(36 - total % 36) % 36]


def make_gstin(state: str, pan: str, entity: str = "1") -> str:
    base = f"{state}{pan}{entity}Z"
    return base + gstin_checksum(base)


def validate_gstin(gstin: str | None) -> tuple[bool, str]:
    if not gstin:
        return False, "GSTIN missing"
    g = gstin.strip().upper()
    if not _GSTIN_RE.match(g):
        return False, "GSTIN format invalid"
    if g[:2] not in STATE_CODES:
        return False, f"Unknown state code {g[:2]}"
    if gstin_checksum(g[:14]) != g[14]:
        return False, "GSTIN checksum failed (likely typo on bill)"
    return True, "ok"


# Section 17(5) CGST Act: credit is blocked on these regardless of a valid invoice.
BLOCKED_CATEGORIES = {
    "Food & Beverages": "Sec 17(5)(b): food & beverages are blocked credit",
    "Personal Expense": "Sec 17(5)(g): goods/services for personal consumption",
    "Motor Vehicle": "Sec 17(5)(a): motor vehicles (seating < 13) are blocked",
    "Club & Membership": "Sec 17(5)(b): club/health/fitness memberships are blocked",
}

EXPENSE_CATEGORIES = [
    "Purchase - Stock in Trade", "Rent", "Professional Fees", "Freight & Logistics",
    "Telephone & Internet", "Repairs & Maintenance", "Capital Asset", "Office Supplies",
    "Food & Beverages", "Personal Expense", "Motor Vehicle", "Club & Membership", "Other",
]


def round2(x: float) -> float:
    return round(float(x) + 1e-9, 2)


def set_off(output: dict, itc: dict) -> dict:
    """Utilise ITC against output liability per Sec 49 / Rule 88A ordering.

    IGST credit -> IGST, then CGST, then SGST.
    CGST credit -> CGST, then IGST.   SGST credit -> SGST, then IGST.
    CGST and SGST credit can never cross-utilise.
    """
    liab = {k: round2(output.get(k, 0)) for k in ("igst", "cgst", "sgst")}
    cred = {k: round2(itc.get(k, 0)) for k in ("igst", "cgst", "sgst")}
    used = {f"{c}->{l}": 0.0 for c in cred for l in liab}

    def use(c: str, l: str):
        amt = min(cred[c], liab[l])
        if amt > 0:
            cred[c] = round2(cred[c] - amt)
            liab[l] = round2(liab[l] - amt)
            used[f"{c}->{l}"] = round2(used[f"{c}->{l}"] + amt)

    for l in ("igst", "cgst", "sgst"):
        use("igst", l)
    use("cgst", "cgst"); use("cgst", "igst")
    use("sgst", "sgst"); use("sgst", "igst")

    return {
        "cash_payable": liab,
        "cash_total": round2(sum(liab.values())),
        "credit_carried_forward": cred,
        "utilisation": {k: v for k, v in used.items() if v},
    }


def late_fee(days_late: int, nil_return: bool = False) -> float:
    """GSTR-3B late fee: Rs 50/day (Rs 20 for nil), capped at Rs 10,000 here for simplicity."""
    if days_late <= 0:
        return 0.0
    return float(min(days_late * (20 if nil_return else 50), 10000))


def inr(x: float) -> str:
    """Indian digit grouping: 1234567 -> ₹12,34,567."""
    neg = x < 0
    s = f"{abs(round(x)):d}"
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:]); head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts) + "," + tail
    return ("-₹" if neg else "₹") + s
