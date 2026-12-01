# Divya Drishti — Hackathon Demo Script & Submission Pack

## 1. Two-to-Three Minute Live Demo Script

### Shot 1 — Open Overview & Live System Health (`0:00 – 0:25`)
- **Action**: Open the landing page (`/`), point at the real **Provider Status** dock pill (`GET /api/v1/health`), then click directly into Overview (`/dashboard`) — no login wall.
- **Narrative**: "Divya Drishti is a shared workspace where Indian families track flight fares, NSE/BSE stocks, and official government job notices in group chat — without trusting raw scraper noise."

### Shot 2 — Room Chat & Natural-Language Watch Creation (`0:25 – 0:55`)
- **Action**: Open a room in `/rooms` -> `/chat/[id]`. Mention `@DivyaDrishti track ITC down 2% on NSE` or `watch BLR to PAT flight below 6000`.
- **Narrative**: "One Hinglish or English message creates a structured, source-backed watch rule stored in the database and monitored automatically."

### Shot 3 — Watch Detail: Scout → Verifier → Lyzr Pipeline (`0:55 – 1:25`)
- **Action**: Click the watch to open `/watches/[id]`. Scroll to the **Scout → Verifier → Lyzr Verification Pipeline** panel and chart history.
- **Narrative**: "Before a price drop triggers an alert, every threshold watch runs through our two-agent BAND workflow: Scout gathers provider evidence, Verifier calls Lyzr for independent verification, and missing evidence automatically downgrades the run to `needs_review`."

### Shot 4 — Alert Detail: BAND Trace & Lyzr Verdict Card (`1:25 – 2:10`)
- **Action**: Open `/alerts`, filter by verdict (`Lyzr verified`), and click into `/alerts/[id]`. Expand the **Verification Timeline** and **Lyzr Verdict Card**, plus vote **YES / NO / WAIT** as the family.
- **Narrative**: "Judges and family members never have to guess why an alert fired. Here is the exact Scout handoff in BAND, the Verifier request, Lyzr's structured `verified` decision with cited Google Finance / Google Flights evidence, latency, and the final family delivery — then the whole room votes in real time over WebSockets."

### Shot 5 — Multi-Mode Travel Planner with Lyzr Fit Verification (`2:10 – 2:45`)
- **Action**: Open `/travel`, search `BLR → PAT` across flights, trains, buses, cabs, and mixed itineraries. Show the provider status pills (honest live vs. missing credentials) and the **Lyzr Itinerary Fit Verification** banner.
- **Narrative**: "Every provider link is live and verified — no fake fares — and Lyzr validates which itinerary actually fits the family's budget and transfer constraints."

---

## 2. Copy-Pasteable Hackathon Submission Text

**Project Name**: Divya Drishti  
**GitHub Repository**: https://github.com/30sharathkumar-ux/edudivya-drusti  
**Live App**: https://divya-drusti.onrender.com  
**Live API & OpenAPI Docs**: https://edudivya-drusti.onrender.com/docs  

**Elevator Pitch**:  
Divya Drishti is a family group-chat watcher and multi-mode travel planner built with FastAPI and Next.js. Families create shared rooms and ask `@DivyaDrishti` in natural English or Hinglish to monitor flight fares, NSE/BSE stocks, or official government job notices. Instead of letting raw scraper noise spam family chats, threshold alerts run through a live **BAND** two-agent room (`Scout` → `Verifier`) backed by **Lyzr** structured verification: `Scout` posts live provider observations and links in BAND (`backend/app/integrations/band_client.py`), `Verifier` calls Lyzr Studio v3 inference (`backend/app/integrations/lyzr_client.py`) for an independent `verified` / `no_change` / `needs_review` judgment, and our monitoring engine (`backend/app/services/monitoring_service.py`) strictly blocks any alert lacking cited evidence before broadcasting verified alerts over WebSockets for family **YES / NO / WAIT** voting.

**Sponsor Tracks**:
- **Best use — BAND**: Real REST integration against `https://app.band.ai/api/v1/agent` (`band_client.py`) coordinating `@Scout` and `@Verifier` handoffs with persisted, redaction-safe `verification_trace` timelines visible on every Watch and Alert page (`frontend/src/components/alerts/verification-timeline.tsx`).
- **Best use — Lyzr**: Independent Studio v3 verification gate (`lyzr_client.py`) producing evidence-cited `verified` / `no_change` / `needs_review` verdicts for watch alerts and travel itinerary fit checks, automatically downgrading ungrounded claims and surfacing verdicts + explanations directly in the UI.

---

## 3. Judge Proof Checklist

- [ ] `GET /api/v1/health` returns live environment, database, BAND, Lyzr, and LLM status without exposing secrets.
- [ ] Seeded rooms (`/rooms`) and active watches (`/watches`) load immediately with zero empty landing states.
- [ ] Clicking a watch (`/watches/[id]`) shows the **Scout → Verifier → Lyzr** panel.
- [ ] Clicking an alert (`/alerts/[id]`) displays the **Lyzr Verdict Card**, source evidence links, and full **BAND Verification Timeline**.
- [ ] `backend/tests/test_verification_trace.py` passes proving `needs_review` and missing-evidence runs never create alerts.
- [ ] `/travel` reports real per-provider statuses (`available`, `missing_credentials`, `no_results`, or `error`) and never fabricates fares.
