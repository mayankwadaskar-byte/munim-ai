"""Generates the demo month (November 2026) for a fictional Pune electronics shop.

Planted problems the agents must catch:
  * duplicate bill (same invoice photographed twice)
  * GSTIN typo on a bill (checksum fails; GSTR-2B has the right one)
  * tax mismatch between bill and GSTR-2B
  * supplier has not filed -> invoice missing from GSTR-2B (ITC at risk)
  * bill in GSTR-2B that the client never sent (missed ITC)
  * restaurant bill (blocked credit u/s 17(5))
  * high-value laptop (capital asset: needs CA judgment on business use)
  * unexplained Rs 25,000 UPI credit in the bank
  * a GST notice (ASMT-10) for August
"""
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from gst import make_gstin  # noqa: E402

OUT = Path(__file__).parent / "seed"
(OUT / "inbox").mkdir(parents=True, exist_ok=True)

CLIENT = {
    "name": "Sharma Electronics",
    "owner": "Rajesh Sharma",
    "owner_phone": "+91 98220 41xxx",
    "gstin": make_gstin("27", "AAPFS4821K"),
    "state": "27",
    "city": "Pune",
    "language": "hi",
    "period": "2026-11",
    "plan": "Munim Monthly - Rs 999",
}

G = {
    "vijay": make_gstin("27", "AABFV2231M"),
    "kiran": make_gstin("24", "BCKPK7781Q"),
    "deccan": make_gstin("27", "AACCD5512R"),
    "omsai": make_gstin("27", "ADQPT3345L"),
    "ganesh": make_gstin("27", "AGEPG9087H"),
    "shreyas": make_gstin("27", "AAKFH6620B"),
    "kulkarni": make_gstin("27", "AVKPK1209D"),
    "bharat": make_gstin("07", "AAGCB4471N"),
    "techworld": make_gstin("29", "AAICT8890F"),
    # customers
    "patil": make_gstin("27", "ABMPP5521C"),
    "goa": make_gstin("30", "AAEFG3312K"),
    "mehta": make_gstin("27", "AAHFM7765J"),
    "rao": make_gstin("36", "AARFR2290E"),
}

# Typo'd GSTIN as printed on Ganesh's bill (one character swapped -> checksum fails)
g = G["ganesh"]
GANESH_TYPO = g[:7] + ("8" if g[7] != "8" else "7") + g[8:]


def bill(name, gstin, addr, inv, date, lines, cgst=0, sgst=0, igst=0, noise=""):
    taxable = sum(q * r for _, _, q, r in lines)
    total = taxable + cgst + sgst + igst
    rows = "\n".join(f"  {d:<28} HSN {h}  {q} x {r:,.2f} = {q*r:,.2f}" for d, h, q, r in lines)
    taxes = []
    if cgst:
        taxes.append(f"CGST @ {cgst/taxable*100:.0f}% : {cgst:,.2f}")
        taxes.append(f"SGST @ {sgst/taxable*100:.0f}% : {sgst:,.2f}")
    if igst:
        taxes.append(f"IGST @ {igst/taxable*100:.0f}% : {igst:,.2f}")
    return f"""{noise}{name.upper()}
{addr}
GSTIN: {gstin}
TAX INVOICE                     Inv No: {inv}
Date: {date}
Bill To: SHARMA ELECTRONICS, Shop 14, Laxmi Road, Pune 411002
GSTIN: {CLIENT['gstin']}
-------------------------------------------------
{rows}
-------------------------------------------------
Taxable Value : {taxable:,.2f}
{chr(10).join(taxes)}
GRAND TOTAL   : {total:,.2f}
Thank you for your business!
"""


inbox = {
    "IMG-20261108-WA0012.txt": bill("Vijay Distributors", G["vijay"], "Lamington Rd, Mumbai", "VD/2611/0412",
                                    "08-11-2026", [("LED TV 43in Smart", "8528", 4, 30000)], cgst=10800, sgst=10800),
    "IMG-20261111-WA0031.txt": bill("Kiran Mobile Accessories", G["kiran"], "Ring Road, Surat, Gujarat", "KMA-889",
                                    "11-11-2026", [("Fast Charger 33W", "8504", 150, 300)], igst=8100),
    "IMG-20261114-WA0007.txt": bill("Deccan Cables Pvt Ltd", G["deccan"], "Bhosari MIDC, Pune", "DC/1123",
                                    "14-11-2026", [("HDMI Cable 2m", "8544", 400, 100)], cgst=3600, sgst=3600),
    "IMG-20261118-WA0044.txt": bill("Om Sai Traders", G["omsai"], "Dwarka, Nashik", "OST/77",
                                    "18-11-2026", [("Room Heater 2000W", "8516", 18, 1300)], cgst=2106, sgst=2106),
    # same Vijay bill, photographed again two days later (slightly different OCR)
    "IMG-20261110-WA0003.txt": bill("Vijay Distributors", G["vijay"], "Lamington Rd., Mumbai", "VD/2611/0412",
                                    "08/11/2026", [("LED TV 43 in Smart", "8528", 4, 30000)], cgst=10800, sgst=10800,
                                    noise="[blurry photo, top cropped]\n"),
    "IMG-20261120-WA0019.txt": bill("Ganesh Electricals", GANESH_TYPO, "Shivaji Nagar, Pune", "GE-2026-331",
                                    "20-11-2026", [("Extension Board 6 socket", "8536", 60, 200)], cgst=1080, sgst=1080),
    "IMG-20261121-WA0052.txt": bill("Hotel Shreyas", G["shreyas"], "Apte Road, Pune", "HS/R/88412",
                                    "21-11-2026", [("Lunch - staff party", "9963", 1, 3200)], cgst=80, sgst=80),
    "IMG-20261101-WA0002.txt": bill("Kulkarni Properties", G["kulkarni"], "Deccan Gymkhana, Pune", "KP/RENT/NOV26",
                                    "01-11-2026", [("Shop rent - November 2026", "9972", 1, 25000)], cgst=2250, sgst=2250),
    "IMG-20261124-WA0061.txt": bill("TechWorld Retail", G["techworld"], "Koramangala, Bengaluru", "TWR/KA/55120",
                                    "24-11-2026", [("Laptop Core i7 16GB", "8471", 1, 85000)], igst=15300),
}
for name, text in inbox.items():
    (OUT / "inbox" / name).write_text(text)

# The bill the client "finds" later in the demo (upload it from the dashboard)
(OUT / "samples").mkdir(exist_ok=True)
_bharat = (
    bill("Bharat Logistics Pvt Ltd", G["bharat"], "Okhla Phase II, New Delhi", "BL/NOV/3321", "16-11-2026",
         [("Freight Mumbai-Pune Nov (GTA)", "9965", 1, 100000)], igst=12000))
(OUT / "samples" / "bharat_logistics_bill.txt").write_text(_bharat)
(Path(__file__).parents[1] / "frontend" / "sample_bharat_bill.txt").write_text(_bharat)

# GSTR-2B: what suppliers actually reported to the GST portal
gstr2b = {
    "gstin": CLIENT["gstin"], "rtnprd": "112026",
    "docdata": {"b2b": [
        {"ctin": G["vijay"], "trdnm": "VIJAY DISTRIBUTORS", "inv": [
            {"inum": "VD/2611/0412", "dt": "08-11-2026", "txval": 120000, "camt": 10800, "samt": 10800, "iamt": 0}]},
        {"ctin": G["kiran"], "trdnm": "KIRAN MOBILE ACCESSORIES", "inv": [
            {"inum": "KMA-889", "dt": "11-11-2026", "txval": 45000, "camt": 0, "samt": 0, "iamt": 8100}]},
        {"ctin": G["deccan"], "trdnm": "DECCAN CABLES PVT LTD", "inv": [
            {"inum": "DC/1123", "dt": "14-11-2026", "txval": 35000, "camt": 3150, "samt": 3150, "iamt": 0}]},
        {"ctin": G["ganesh"], "trdnm": "GANESH ELECTRICALS", "inv": [
            {"inum": "GE-2026-331", "dt": "20-11-2026", "txval": 12000, "camt": 1080, "samt": 1080, "iamt": 0}]},
        {"ctin": G["shreyas"], "trdnm": "HOTEL SHREYAS", "inv": [
            {"inum": "HS/R/88412", "dt": "21-11-2026", "txval": 3200, "camt": 80, "samt": 80, "iamt": 0}]},
        {"ctin": G["kulkarni"], "trdnm": "KULKARNI PROPERTIES", "inv": [
            {"inum": "KP/RENT/NOV26", "dt": "01-11-2026", "txval": 25000, "camt": 2250, "samt": 2250, "iamt": 0}]},
        {"ctin": G["techworld"], "trdnm": "TECHWORLD RETAIL", "inv": [
            {"inum": "TWR/KA/55120", "dt": "24-11-2026", "txval": 85000, "camt": 0, "samt": 0, "iamt": 15300}]},
        # client never sent this bill
        {"ctin": G["bharat"], "trdnm": "BHARAT LOGISTICS PVT LTD", "inv": [
            {"inum": "BL/NOV/3321", "dt": "16-11-2026", "txval": 100000, "camt": 0, "samt": 0, "iamt": 12000}]},
        # Om Sai Traders has not filed GSTR-1 -> absent
    ]},
}
(OUT / "gstr2b_112026.json").write_text(json.dumps(gstr2b, indent=2))

sales = [
    ("SE/26-27/0211", "03-11-2026", "Patil Home Appliances", G["patil"], "8528", 180000, 18),
    ("SE/26-27/0212", "09-11-2026", "Goa Electro Mart", G["goa"], "8504", 95000, 18),
    ("SE/26-27/0213", "15-11-2026", "Mehta Enterprises", G["mehta"], "8544", 60000, 18),
    ("SE/26-27/0214", "22-11-2026", "Rao Digital", G["rao"], "8516", 75000, 18),
    ("POS-W1", "07-11-2026", "Counter sales week 1", "", "8528", 52000, 18),
    ("POS-W2", "14-11-2026", "Counter sales week 2", "", "8504", 61000, 18),
    ("POS-W3", "21-11-2026", "Counter sales week 3", "", "8516", 47000, 18),
    ("POS-W4", "30-11-2026", "Counter sales week 4", "", "8544", 50000, 18),
]
with open(OUT / "sales_register.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["invoice_no", "date", "customer", "customer_gstin", "hsn", "taxable_value", "gst_rate"])
    w.writerows(sales)

bank = [
    ("01-11-2026", "NEFT-KULKARNI PROPERTIES-RENT NOV", 29500, 0),
    ("03-11-2026", "ATM WDL PUNE LAXMI RD", 20000, 0),
    ("06-11-2026", "NEFT CR-PATIL HOME APPLIANCES-SE0211", 0, 212400),
    ("08-11-2026", "CASH DEP PUNE BR", 0, 61360),
    ("10-11-2026", "RTGS-VIJAY DISTRIBUTORS-VD0412", 141600, 0),
    ("12-11-2026", "NEFT-KIRAN MOBILE ACC-KMA889", 53100, 0),
    ("13-11-2026", "UPI CR-RAHUL S-9881xxxxxx@okicici", 0, 25000),
    ("15-11-2026", "CASH DEP PUNE BR", 0, 71980),
    ("16-11-2026", "NEFT-DECCAN CABLES-DC1123", 47200, 0),
    ("17-11-2026", "NEFT-BHARAT LOGISTICS-FREIGHT NOV", 112000, 0),
    ("18-11-2026", "IMPS CR-GOA ELECTRO MART-SE0212", 0, 112100),
    ("19-11-2026", "UPI-OM SAI TRADERS-OST77", 27612, 0),
    ("20-11-2026", "NEFT CR-MEHTA ENTERPRISES-INV213", 0, 70800),
    ("21-11-2026", "UPI-HOTEL SHREYAS", 3360, 0),
    ("22-11-2026", "UPI-GANESH ELECTRICALS", 14160, 0),
    ("22-11-2026", "CASH DEP PUNE BR", 0, 55460),
    ("24-11-2026", "CARD-TECHWORLD RETAIL BLR", 100300, 0),
    ("25-11-2026", "BILLDESK-MSEDCL ELECTRICITY", 6420, 0),
    ("28-11-2026", "CHRG-SMS ALERT+GST", 354, 0),
]
with open(OUT / "bank_statement_hdfc_nov.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["date", "narration", "debit", "credit"])
    w.writerows(bank)

(OUT / "notice_asmt10.txt").write_text(f"""GOVERNMENT OF MAHARASHTRA - GOODS AND SERVICES TAX DEPARTMENT
FORM GST ASMT-10   [See rule 99(1)]
Reference No: ZD2710260098431      Date: 21-11-2026
To: SHARMA ELECTRONICS   GSTIN: {CLIENT['gstin']}
Tax Period: August 2026

Notice for intimating discrepancies in the return after scrutiny

On scrutiny of returns filed for the above period, the following discrepancy is noticed:
  Output tax declared in GSTR-1 : Rs 1,02,300.00
  Output tax declared in GSTR-3B: Rs   96,900.00
  Short payment of tax          : Rs    5,400.00

You are requested to explain the reasons for the discrepancy within 30 days from the
date of this notice, failing which proceedings in accordance with law may be initiated.

Proper Officer, Ward 14, Pune
""")

# Firm memory: what our books already know about this client's past periods
history = {
    "2026-08": {
        "gstr1_tax": 102300, "gstr3b_tax": 96900,
        "credit_notes": [{"no": "CN/08/014", "date": "28-08-2026", "customer": "Patil Home Appliances",
                          "customer_gstin": G["patil"], "taxable": 30000, "tax": 5400,
                          "reason": "Return of 2 damaged LED TVs",
                          "reported_in_3b": "2026-08", "reported_in_gstr1": "2026-09 (amendment table 9B)"}],
    },
    "known_parties": {"RAHUL S": None, "MSEDCL": "Electricity (no GST)"},
}
(OUT / "client.json").write_text(json.dumps({"client": CLIENT, "history": history, "ganesh_correct_gstin": G["ganesh"]}, indent=2))
print("Seed written to", OUT, "client GSTIN", CLIENT["gstin"])
