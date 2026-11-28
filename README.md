# Munim AI: the AI-run accounting firm

![Dashboard](docs/dashboard.png)

> Small shops send bills on WhatsApp. Munim does their books, files GST every month and
> answers tax notices for ₹999/month. A human CA steps in only for real judgment calls.

Small businesses pay a CA ₹3–5k a month for GST compliance, or go without because they're
too small for a firm to bother with. Munim doesn't sell those businesses a tool. It **is the
firm**: seven agents do the whole monthly close, and one CA can supervise hundreds of clients
instead of fifty.

## What happens in the demo (≈3 minutes)

1. **Run November close.** The owner's WhatsApp dump arrives: 9 bill photos, bank statement, sales register, plus a GST notice by email.
2. Agents work live in the activity feed:

| Agent | Does | Catches in the demo |
|---|---|---|
| Intake | Classifies every document | 12 documents, 4 kinds |
| Bookkeeper | Reads bills (Claude vision/extraction), validates GSTIN, categorises, posts journal | duplicate photo, GSTIN typo, restaurant bill (blocked u/s 17(5)), laptop = capital asset |
| Reconciler | Books ↔ GSTR-2B, bank ↔ invoices | ₹12,000 ITC the client never sent a bill for, ₹4,212 at risk (supplier didn't file), ₹900 tax mismatch, ₹25,000 unexplained UPI credit, unpaid receivable |
| Notice handler | Reads ASMT-10, finds the cause in past books, drafts ASMT-11 | ₹5,400 "short payment" is really a credit-note timing difference |
| Supervisor | Routes judgment calls to the CA, settles everything else | 6 CA items, the rest automated with an audit trail |
| Compliance | Builds GSTR-1 + GSTR-3B, applies the Sec 49 set-off order, tracks due dates | Cash payable, portal-format JSON |
| Client comms | Hinglish WhatsApp to owner, reminders to suppliers | asks owner about the ₹25k, chases suppliers |

3. **Owner replies** "Rahul mera bhai hai, udhaar diya tha". The comms agent classifies it as a loan (no GST) and closes the review.
4. **Owner sends the missing Bharat Logistics bill.** It's booked instantly and ₹12,000 of credit is secured.
5. **CA signs off** on the remaining items. Cash payable drops from ₹77,400 to ₹41,640 as each approval lands.
6. **File.** A mock ARN comes back and the owner gets a WhatsApp confirmation.

## Design principles (say these to judges)

- **LLMs read and write; code does law and money.** Claude extracts bills, categorises, talks to the owner and drafts notice replies. GSTIN checksums, blocked credit, Rule 36(4) limits, Sec 49 set-off and tax math are deterministic and unit-tested (`tests/`).
- **Conservative by default.** No ITC enters the return until a CA approves it, and nothing is filed while a review is open.
- **Explicit escalation policy** (`backend/agents/supervisor.py`): mismatches, GSTIN fixes, capital assets above ₹10k ITC, claims without a bill in hand, unexplained credits, confidence below 0.8, and every reply to the department.
- **Never fails on stage.** Without an API key every agent falls back to a rules engine. With a key, the badge reads "Agents: Claude".

## Run

```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=sk-ant-...   # optional: enables Claude agents
./run.sh                               # http://localhost:8000
```

- `MUNIM_OFFLINE=1`: force the rules engine
- `MUNIM_DEMO_DELAY=0.7`: seconds between agent steps (pacing for the audience); `0` for instant
- `MUNIM_MODEL`: defaults to `claude-opus-5-5`
- Tests: `MUNIM_OFFLINE=1 MUNIM_DEMO_DELAY=0 python -m pytest -q`
- Regenerate demo data: `python data/generate_seed.py`

Upload a real bill photo or PDF with 📎 in the WhatsApp pane. In Claude mode it's read with vision.

## Layout

```
backend/
  app.py              FastAPI: /api/state, run, decide, chat, upload, file, export
  pipeline.py         orchestrator for the monthly close
  gst.py              GSTIN checksum, blocked credit, set-off, late fee, ₹ formatting
  llm.py              Claude wrapper (structured outputs) with offline fallback
  agents/             bookkeeper, reconciler, supervisor, compliance, comms (+ notice handler)
frontend/index.html   single-file dashboard (no build step)
data/generate_seed.py fictional client "Sharma Electronics", Pune, Nov 2026, with planted problems
tests/                GST logic + end-to-end close
```

## Roadmap after the hackathon

Real GSP/ASP API for GSTR-2B pull and filing · WhatsApp Business API · Tally/Zoho export ·
TDS, payroll, ITR · working-capital loans underwritten on books we already keep.

*All businesses, people and GSTINs in the demo data are fictional.*
