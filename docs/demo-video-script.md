# Munim AI: demo video script (3 minutes)

Team CodingChallengers · Homingo Hack Days: Online AI Hackathon

Roughly 430 spoken words, about 3 minutes at a calm pace. **SCREEN** is what to show, **SAY** is the voiceover.

---

## Before you hit record

- [ ] Open https://munim-ai-b08p.onrender.com 2 minutes early so the free server wakes up
- [ ] Click **Reset** so the dashboard starts empty
- [ ] Open the deck in presentation mode in a second tab
- [ ] Browser zoom at 90–100%, other tabs and notifications closed
- [ ] Optional: add `ANTHROPIC_API_KEY` on Render so the badge reads **"Agents: Claude"**
- [ ] Do one practice run, then **Reset** again

---

## 0:00–0:15 · Hook

**SCREEN:** Slide 1 (cover)

**SAY:**
"Every small shop in India needs a munim, an accountant, to keep its books and file GST every month. We're team CodingChallengers, and we built Munim AI: an accounting firm run by AI agents, that a shop owner talks to on WhatsApp."

## 0:15–0:35 · Problem

**SCREEN:** Slide 2 (the problem)

**SAY:**
"Today that work is mostly data entry. Bills arrive as blurry WhatsApp photos. Tax credit gets lost when a bill goes missing or a supplier doesn't file. A GST notice causes panic. And the smallest shops are often too small for a CA firm to bother with."

## 0:35–0:55 · Solution

**SCREEN:** Slide 3, then slide 4 (the seven agents)

**SAY:**
"So we didn't build a tool for accountants. We built the firm itself. The owner sends bills on WhatsApp, seven agents do the month's work, a human CA approves only the judgment calls, and the return gets filed. All for 999 rupees a month. Let me show you."

## 0:55–1:20 · Run the close

**SCREEN:** Switch to the live site. Click **▶ Run November close**. Let the agent feed fill.

**SAY:**
"This is Sharma Electronics, a fictional electronics shop in Pune. The owner has just sent November's bills, the bank statement and the sales register on WhatsApp, on the left. In the middle, our agents are working live: intake sorts the documents, the bookkeeper reads every bill and checks every GSTIN, and the reconciler matches everything against the government's GSTR-2B data and the bank."

## 1:20–1:45 · What it caught

**SCREEN:** Point at the KPI row, then scroll the **CA review** tab slowly.

**SAY:**
"Look at what it caught. A bill photographed twice, booked only once. A typo in a supplier's GSTIN. A restaurant bill whose credit is blocked by law. And 12,000 rupees of tax credit for a bill the owner never even sent us. It also read a GST notice, traced it to a credit-note timing difference, and drafted the formal reply."

## 1:45–2:00 · The owner on WhatsApp

**SCREEN:** Click **📎 Send missing Bharat bill**, then **"Rahul is my brother, it's a loan"**.

**SAY:**
"Munim asked the owner two things on WhatsApp, in Hinglish. He sends the missing bill, and it's booked instantly. He explains a 25,000 rupee bank credit was a loan from his brother, so no GST is due, and the review closes on its own."

## 2:00–2:20 · CA sign-off and filing

**SCREEN:** Click **Accept all ★ recommendations**. Pause on **GST cash payable**. Click **File GSTR-1 + 3B**. Show the WhatsApp confirmation.

**SAY:**
"Only the judgment calls reach the CA, each with a recommendation. One click to approve. Watch tax payable: it started at 77,400 and is now 41,640. And it's filed. The owner gets the confirmation on WhatsApp."

## 2:20–2:40 · Why you can trust it

**SCREEN:** Back to the deck, slide 6 (trust)

**SAY:**
"Why trust AI with tax? Because Claude only reads and writes: bills, categories, messages, notice drafts. The law and the money are plain, tested code. And nothing is claimed or filed until a CA approves it."

## 2:40–3:00 · Business and close

**SCREEN:** Slide 7, then slide 8

**SAY:**
"At 999 rupees a shop, our target is one CA supervising 500 shops instead of 50. GST is our way in. Next come real filing through a GST Suvidha Provider, WhatsApp Business, TDS, payroll and income tax returns. Munim AI: every shop's accountant, on WhatsApp. Thank you."

---

## Recording tips

- Record the screen and voice separately if you can, then lay the voice over the video. It's much easier to fix mistakes.
- If the agent feed finishes before you stop talking, just hover on the feed. Don't click ahead.
- Keep the cursor still while you talk, and move it only to point at what you're describing.
- Links to put in the video description: the live site, github.com/mayankwadaskar-byte/munim-ai and the deck.
