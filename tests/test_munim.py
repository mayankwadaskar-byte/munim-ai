"""Run: MUNIM_OFFLINE=1 MUNIM_DEMO_DELAY=0 python -m pytest -q"""
import os
import sys
from pathlib import Path

os.environ.setdefault("MUNIM_OFFLINE", "1")
os.environ.setdefault("MUNIM_DEMO_DELAY", "0")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import gst  # noqa: E402
import pipeline  # noqa: E402
import state  # noqa: E402
from agents import comms  # noqa: E402


def test_gstin_checksum():
    g = gst.make_gstin("27", "AAPFS4821K")
    assert gst.validate_gstin(g)[0]
    typo = g[:7] + ("8" if g[7] != "8" else "7") + g[8:]
    assert not gst.validate_gstin(typo)[0]
    assert not gst.validate_gstin("99AAPFS4821K1ZP")[0]


def test_setoff_order_never_crosses_cgst_sgst():
    r = gst.set_off({"igst": 0, "cgst": 100, "sgst": 1000}, {"igst": 0, "cgst": 900, "sgst": 0})
    assert r["cash_payable"] == {"igst": 0, "cgst": 0, "sgst": 1000}
    assert r["credit_carried_forward"]["cgst"] == 800


def test_setoff_igst_first():
    r = gst.set_off({"igst": 30600, "cgst": 40500, "sgst": 40500}, {"igst": 35400, "cgst": 17280, "sgst": 17280})
    assert r["cash_total"] == 41640
    assert r["utilisation"]["igst->cgst"] == 4800


def test_inr_grouping():
    assert gst.inr(111600) == "₹1,11,600"
    assert gst.inr(1234567) == "₹12,34,567"
    assert gst.inr(999) == "₹999"


def _close():
    state.reset()
    pipeline.run_month()
    return state.S


def test_month_close_catches_planted_problems():
    S = _close()
    assert sum(p["status"] == "duplicate" for p in S["purchases"]) == 1
    rc = S["recon"]["summary"]
    assert (rc["mismatch"], rc["gstin_fix"], rc["missing_in_2b"]) == (1, 1, 1)
    assert rc["itc_found"] == 12000 and rc["itc_at_risk"] == 4212
    types = {r["type"] for r in S["reviews"]}
    assert {"ITC mismatch", "GSTIN correction", "Capital asset", "Missed ITC",
            "Unexplained credit", "Notice reply"} <= types
    # nothing unapproved goes into the return
    assert S["returns"]["summary"]["cash_payable"] == 77400
    assert not S["returns"]["summary"]["ready_to_file"]


def test_full_flow_to_filing():
    S = _close()
    seed = Path(__file__).resolve().parents[1] / "data" / "seed" / "samples" / "bharat_logistics_bill.txt"
    pipeline.ingest_upload("bharat.txt", seed.read_bytes())
    comms.handle_owner_message("Rahul mera bhai hai, udhaar diya tha")
    pipeline.recompute()
    for r in list(S["reviews"]):
        if r["status"] == "open":
            pipeline.decide(r["key"], r["recommended"])
    s = S["returns"]["summary"]
    assert s["ready_to_file"] and s["cash_payable"] == 41640
    assert pipeline.file_returns()["arn"].startswith("AA27")


def test_unexplained_credit_as_sale_adds_liability():
    S = _close()
    key = next(r["key"] for r in S["reviews"] if r["type"] == "Unexplained credit")
    before = S["returns"]["summary"]["output_tax"]
    pipeline.decide(key, "sale")
    assert round(S["returns"]["summary"]["output_tax"] - before, 2) == 3813.56
