# Sponsor Integration Map — BAND & Lyzr

This file maps every BAND and Lyzr claim in **Divya Drishti** directly to its implementation, tests, and visible UI surfaces.

---

## Primary Track — Best use — BAND

### Product Role
BAND is the agent collaboration room behind every threshold watch alert (flight fares, stock threshold moves, and shopping price targets). Instead of forwarding raw scraper deltas straight into a family chat, a **Scout** agent and a **Verifier** agent coordinate inside a real BAND room (`https://app.band.ai`) before any notification reaches the family.

### How It Works in Code
- **Real REST Client**: [`backend/app/integrations/band_client.py`](backend/app/integrations/band_client.py)
  - Targets BAND's Agent REST API (`https://app.band.ai/api/v1/agent`) with `X-API-Key` authentication.
  - Resolves room participant handles via `GET /chats/{room_id}/participants`.
  - Posts mention-scoped agent handoffs via `POST /chats/{room_id}/messages` (`{"message": {"content": "...", "mentions": [{"handle": ...}]}}`).
  - `post_scout_candidate(...)` hands off the candidate observation, watch target, and source links to the Verifier handle.
  - `post_verifier_decision(...)` posts the Lyzr verdict, confidence score, evidence links, and final `ALERT DELIVERED` / `SUPPRESSED` outcome to the room owner.
- **Orchestration & Safety Enforcement**: [`backend/app/services/monitoring_service.py`](backend/app/services/monitoring_service.py)
  - Calls Scout → invokes Lyzr → validates evidence → posts Verifier decision → records structured `verification_trace` entries (agent handle, action, status, sanitized URLs, timestamp, decision).
  - Never stores API keys, tokens, or raw query-string secrets in `verification_trace` ([`backend/app/utils/validators.py`](backend/app/utils/validators.py) `sanitize_url`).
- **Database Persistence & API**:
  - [`backend/app/models/alert.py`](backend/app/models/alert.py) stores `verification_trace` (`JSON`).
  - [`backend/app/core/database.py`](backend/app/core/database.py) runs a guarded forward-only startup migration for SQLite and PostgreSQL.
  - [`backend/app/schemas/alert.py`](backend/app/schemas/alert.py) and [`backend/app/api/alerts.py`](backend/app/api/alerts.py) expose `verification_trace` on `/api/v1/alerts` and `/api/v1/alerts/{id}`.
- **WebSocket Listener (optional real-time room stream)**: [`backend/app/workers/band_listener.py`](backend/app/workers/band_listener.py).

### Visible UI Proof
- **Alert Card (`frontend/src/components/alerts/alert-card.tsx`)**: Expandable **Verification Timeline** summary toggle + explicit verdict badge.
- **Alert Detail (`frontend/src/app/(app)/alerts/[id]/page.tsx`)**: Full **Verification Timeline** rendered by [`frontend/src/components/alerts/verification-timeline.tsx`](frontend/src/components/alerts/verification-timeline.tsx) showing timestamps, Scout/Verifier handles, BAND room link, and final delivery decision.
- **Watch Detail (`frontend/src/app/(app)/watches/[id]/page.tsx`)**: **Scout → Verifier → Lyzr** pipeline panel reflecting live status from `/api/v1/health`.

---

## Secondary Track — Best use — Lyzr

### Product Role
Lyzr provides the independent verification gate that decides whether a candidate watch crossing or multi-mode travel comparison is backed by real, current evidence before families act on it.

### How It Works in Code
- **Lyzr Studio v3 Inference Client**: [`backend/app/integrations/lyzr_client.py`](backend/app/integrations/lyzr_client.py)
  - Calls `POST https://agent-prod.studio.lyzr.ai/v3/inference/chat/` with `x-api-key` authentication, `user_id`, `agent_id`, `session_id`, and grounded candidate prompt.
  - Parses JSON verdicts into three explicit states: `verified`, `no_change`, or `needs_review` (normalizing synonym statuses like `uncertain`, `ambiguous`, or `flagged` to `needs_review`).
  - Measures exact wall-clock `latency_ms`.
- **Evidence Rule Enforcement**: [`backend/app/services/monitoring_service.py`](backend/app/services/monitoring_service.py)
  - If Lyzr returns `verified` with empty `source_evidence`, the backend automatically downgrades the status to `needs_review` and **suppresses alert creation**.
  - Only `verified` checks with non-empty cited evidence reach `alert_service.create_alert`.
- **Multi-Mode Travel Fit Verification**: [`backend/app/services/travel_service.py`](backend/app/services/travel_service.py)
  - Sends live top travel options to `LyzrClient.verify_travel_options(...)` to validate budget/preference fit and surface warnings + latency.
- **Tests**: [`backend/tests/test_verification_trace.py`](backend/tests/test_verification_trace.py) verifies trace persistence, `needs_review` alert suppression, evidence-missing downgrade, URL redaction, and single-provider error isolation.

### Visible UI Proof
- **Lyzr Verdict Card (`frontend/src/components/alerts/verification-timeline.tsx`)**: Displays verdict badge (`Lyzr verified`, `Needs review`, or `No change`), plain-language explanation, cited evidence links, latency, and the active evidence rule.
- **Travel Planner (`frontend/src/app/(app)/travel/page.tsx`)**: Displays **Lyzr Itinerary Fit Verification** banner with recommended option ID, latency pill, warnings, and honest unavailable fallback state if Lyzr fails.
- **Safety Guarantee**: The UI never displays a `verified` badge when `verification_status` is `needs_review` or `no_change`.
