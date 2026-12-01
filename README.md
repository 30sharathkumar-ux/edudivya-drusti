# Divya Drishti

Divya Drishti is a group-chat search, monitoring, and multi-mode travel planning assistant.
A member can mention `@DivyaDrishti` (or `Divya Drishti` / `@Nazar`) in a room chat for
cited web or shopping results, ask it to watch flights, stocks, prices, jobs, or news,
or compare multi-mode trips on `/travel`. Searches return cited results immediately;
watches are checked by the scheduler and create alerts only when a real change occurs.

The product runs with real provider data only. There is no in-browser demo mode and no
runtime fallback to mock prices, fares, or notices. The optional `scripts.seed_rooms`
command seeds starter family rooms (`Family Travel` and `Money & Jobs`) with validated
watch rules; all observed prices, fares, and notices still come from live providers, and
missing optional provider keys clearly report `unavailable` / `missing_key`.

---

## 1. Architecture

```
Frontend (Next.js — warm editorial UI)
  landing / auth / dashboard / rooms / chat / travel / watches / alerts / voting
        │  REST + Native WebSockets (/api/v1/ws/rooms/{id}, /api/v1/ws/notifications)
        ▼
FastAPI backend
  rooms ─ messages ─ ws ─ travel ─ watches ─ alerts ─ votes ─ internal
        │
        ├── deterministic parser + local Ollama fallback
        ├── APScheduler checks active watches & daily morning brief
        ├── SerpApi: Google Flights / Google Maps Directions / Google Finance / Google Search & News
        ├── Optional Travel APIs: Google Maps Routes (GOOGLE_MAPS_API_KEY) & Amadeus Flight Offers
        ├── You.com: Research / Finance Research for cited explanations
        ├── Lyzr: Structured verification of watch triggers & travel itineraries
        ├── BAND: Scout→Verifier agent collaboration room (live WebSocket + REST)
        └── SQLite (WAL) or PostgreSQL through DATABASE_URL
```

### How we use BAND and Lyzr

When threshold-based watches (`flight`, `stock`, and price-threshold `topic` watches) cross a rule, **Divya Drishti** enforces an explicit two-agent collaboration + independent verification gate before notifying the family:

```
Provider Observation (SerpApi / You.com)
        │
        ▼
[1] BAND Scout (@Scout) ── posts candidate observation + cited links ──▶ BAND Room (app.band.ai)
        │
        ▼
[2] BAND Verifier (@Verifier) ── sends evidence & watch rule ──────────▶ Lyzr Studio v3 Agent
        │                                                                      │
        │                                             returns verified / no_change / needs_review
        ▼                                                                      │
[3] Evidence Guardrail (monitoring_service.py) ◀───────────────────────────────┘
        │  - verified WITHOUT source_evidence ──▶ auto-downgraded to needs_review (no alert)
        │  - no_change / needs_review ──────────▶ Verifier records hold in BAND room (no alert)
        │  - verified WITH source_evidence ─────▶ Verifier posts delivery + saves alert + WS push
        ▼
Alert Detail & Watch Detail UI (Band Timeline + Lyzr Verdict Card + Family YES/NO/WAIT Vote)
```

Key implementation modules and contracts:

- **BAND REST client**: [`backend/app/integrations/band_client.py`](backend/app/integrations/band_client.py) — calls BAND Agent REST API (`https://app.band.ai/api/v1/agent` with `X-API-Key`) for room participant resolution (`GET /chats/{room_id}/participants`) and mention-scoped Scout → Verifier handoff posts (`POST /chats/{room_id}/messages`).
- **Lyzr Studio v3 client**: [`backend/app/integrations/lyzr_client.py`](backend/app/integrations/lyzr_client.py) — calls `POST https://agent-prod.studio.lyzr.ai/v3/inference/chat/` with `x-api-key` for both threshold watch verification and `/travel` itinerary fit verification, normalizing `uncertain`/`ambiguous`/`flagged` into `needs_review` and tracking `latency_ms`.
- **Verification orchestration & evidence rule**: [`backend/app/services/monitoring_service.py`](backend/app/services/monitoring_service.py) — runs Scout → Verifier → Lyzr, downgrades any `verified` verdict missing cited `source_evidence` to `needs_review`, blocks alerts for non-`verified` outcomes, and persists a redacted `verification_trace` (query tokens scrubbed via `sanitize_url`).
- **Failure behavior**: If Lyzr or BAND fails or is unconfigured, threshold checks record the trace status honestly without crashing, and `/travel` surfaces any `lyzr_analysis.error` while keeping live provider booking links usable.
- **Proof & Demo Docs**: See [`SPONSORS.md`](SPONSORS.md) and [`DEMO.md`](DEMO.md) for the exact claim-to-code map and judge demo walkthrough.

Job and `"new_results"` topic watches bypass the threshold gate and use You.com research + direct alert creation.

### What happens to one message

1. A user mentions `@DivyaDrishti` (or `Divya Drishti` / `@Nazar`) with a question, such as `phones under 60000`.
2. For a one-time question, local Ollama refines the search wording without supplying
   results. SerpApi fetches current listings or web results, and You.com adds a sourced
   research summary when available.
3. Divya Drishti replies in the room via REST + WebSocket broadcast with the results,
   source links, and a short question to narrow the results (for example, preferred phone
   brand or storage size).
4. A user can instead explicitly ask Divya Drishti to watch or alert them, such as
   `@DivyaDrishti track SSC CGL notification`. The backend parses and validates a watch rule.
5. The scheduler checks due watches with SerpApi; a real change creates a source-backed,
   deduplicated alert, and You.com explains it when available.
6. Alerts are saved to the database and pushed live over native FastAPI WebSockets to
   connected room members, where everyone can vote **YES / NO / WAIT** or mark a flight
   as booked. A daily morning brief summarizes the rooms.

---

## 2. Prerequisites

- Python 3.11+
- Node.js 20+ and npm
- Ollama (default local parser; no API key) or an OpenAI-compatible LLM
- SerpApi key for live search, shopping results, flight/transit/driving travel planner, and watch checks
- You.com key for sourced research summaries and alert explanations (direct search results
  still appear if You.com is unavailable)
- Optional: `GOOGLE_MAPS_API_KEY` (Google Maps Routes API `computeRoutes` for transit/driving)
- Optional: `AMADEUS_CLIENT_ID`, `AMADEUS_CLIENT_SECRET`, `AMADEUS_ENV` (Amadeus Self-Service Flight Offers)
- Optional: Lyzr Enterprise API key and Agent ID (for structured watch & itinerary verification)
- Optional: BAND agent credentials (Scout + Verifier agent IDs/keys, room ID) for live collaboration

---

## 3. Backend setup

```bash
cd backend
python -m venv .venv
source .venv/Scripts/activate       # Windows bash
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env                # then fill in provider keys
```

Required `.env` values for a full setup:

```dotenv
APP_ENV=development
DATABASE_URL=sqlite:///./nazar.db
FRONTEND_URL=http://localhost:3000

SERPAPI_API_KEY=...
YOU_API_KEY=...

# Default local parser (no key needed)
LLM_PROVIDER=ollama
LLM_BASE_URL=http://localhost:11434
LLM_OLLAMA_MODEL=llama3.2:3b

# Optional dedicated multi-mode travel providers
GOOGLE_MAPS_API_KEY=
AMADEUS_CLIENT_ID=
AMADEUS_CLIENT_SECRET=
AMADEUS_ENV=test

# Optional Lyzr Enterprise (structured watch verification)
LYZR_ENABLED=false
LYZR_API_KEY=
LYZR_AGENT_ID=
LYZR_AGENT_URL=

# Optional BAND (Scout→Verifier agent collaboration room)
BAND_ENABLED=false
BAND_SCOUT_AGENT_ID=
BAND_SCOUT_API_KEY=
BAND_VERIFIER_AGENT_ID=
BAND_VERIFIER_API_KEY=
BAND_ROOM_ID=
BAND_API_HOST=https://app.band.ai
BAND_WS_HOST=wss://app.band.ai
```

Start Ollama:

```bash
ollama serve
ollama pull llama3.2:3b
```

Start the API:

```bash
cd backend
.venv/Scripts/python.exe -m uvicorn app.main:app --reload --port 8000
```

Check it:

```bash
curl http://localhost:8000/api/v1/health
# OpenAPI: http://localhost:8000/docs
```

The health response reports database status, scheduler status, configured providers,
and the resolved LLM provider/model/base URL. It never returns provider secrets.

### BAND WebSocket Listener (optional, for live agent collaboration)

If `BAND_ENABLED=true` and credentials are configured, run the WebSocket listener
to receive live mentions and room messages in the BAND collaboration room:

```bash
cd backend
.venv/Scripts/python.exe -m workers.band_listener
```

This keeps a persistent WebSocket connection to BAND, enabling the Scout and Verifier
agents to receive @mentions and human replies in real time. The listener is optional;
the REST-based Scout→Verifier handoff works without it.

### Two starter rooms (optional, explicit)

This command creates or reuses a local account and seeds **two rooms** with real,
validated watch rules. It does not insert any sample prices, fares or notices.

```bash
cd backend
.venv/Scripts/python.exe -m scripts.seed_rooms
```

Defaults:

- Workspace user: `workspace@divyadrishti.local`
- Rooms: **Family Travel** (BLR → PAT below ₹6,000) and **Money & Jobs**
  (ITC 3% move, SSC CGL official notice watch)

Use your own workspace email and display name:

```bash
.venv/Scripts/python.exe -m scripts.seed_rooms \
  --email you@example.com --name "Your Name"
```

The command is idempotent: running it again does not duplicate rooms or watches.
Charts and latest values stay empty until the scheduler makes real provider checks.

---

## 4. Frontend setup

```bash
cd frontend
cp .env.example .env.local
# edit .env.local
npm install
npm run dev
```

Frontend environment:

```dotenv
NEXT_PUBLIC_API_URL=http://localhost:8000
```

Open `http://localhost:3000`, register or log in, and use the seeded rooms or create
your own. All provider API keys and secrets belong only in `backend/.env`.

### Multi-Mode Travel Planner (`/travel`)

- Compare live **flights** (`google_flights` via SerpApi or optional Amadeus), **trains** & **buses** (`google_maps_directions` via SerpApi or optional Google Maps Routes API), **cabs / local transfers**, and **mixed itineraries** (e.g. Train + Local Cab or Flight + Airport Cab).
- Endpoints: `POST /api/v1/travel/search` and `POST /api/v1/travel/share` (posts normalized itinerary cards to a room via native WebSockets).
- Optional provider credentials:
  - `SERPAPI_API_KEY` (already powers Google Flights and Google Maps Transit/Driving)
  - `GOOGLE_MAPS_API_KEY` (optional direct Google Maps Routes API `computeRoutes`)
  - `AMADEUS_CLIENT_ID`, `AMADEUS_CLIENT_SECRET`, `AMADEUS_ENV` (optional Amadeus Self-Service Flight Offers)
- Booking always requires the traveler's explicit click on the official provider booking link; Divya Drishti never purchases tickets automatically.

---

## 5. Complete user flow

1. **Open the app directly** from `/` into Overview (`/dashboard`) or Travel Planner (`/travel`) without any login or registration.
2. **Create a room** or use the two seeded rooms. Every room has an owner, members and
   an invite code. Share the invite link or WhatsApp link from the room page.
3. **Join a room** with a code or `/join/<code>` link.
4. **Chat with Divya Drishti** in `/chat/<roomId>` over native FastAPI WebSockets
   (`/api/v1/ws/rooms/{roomId}`) with automatic reconnect and live room updates. Mention
   `@DivyaDrishti` (or `Divya Drishti` / `@Nazar`).
5. **Plan multi-mode trips** in `/travel` to compare cheapest, fastest, and best-fit
   options across flights, trains, buses, cabs, and mixed itineraries with plain-language
   tradeoffs, explicit provider booking links, saved flight watches, or room sharing.
6. **Ask for a watch** in natural language. The chat reply creates the watch and posts a
   bot confirmation. You can also create one from `/watches` using the form.
7. **See live checks** on `/watches`: latest value, sparkline, last/next check. The watch
   detail page shows the full price history and previous alerts from `watch_history`.
8. **Receive an alert** in `/alerts` (plus account-wide WebSocket notifications at
   `/api/v1/ws/notifications`) and in the room chat when the rule crosses. Each alert
   contains the observed value, an explanation, sources, verification status, and an
   alert-specific vote summary.
9. **Vote** YES / NO / WAIT. Votes are scoped to the room and broadcast live to members.
10. **Mark a flight as booked** from an alert. The watch becomes `completed` and the
    scheduler stops checking it.
11. **Morning brief** is sent by the scheduler to configured rooms with the previous
    day's activity. Internal endpoints can trigger a check or brief manually.

The dashboard lists watches and alerts across all rooms the signed-in user belongs to.
The backend's `GET /watches` and `GET /alerts` are account-wide when `room_id` is omitted.

---

## 6. API map

| Area | Endpoints |
| --- | --- |
| Rooms | `GET/POST /api/v1/rooms`, `GET /api/v1/rooms/{id}`, `POST /api/v1/rooms/join/{code}`, `POST /api/v1/rooms/{id}/invite`, `GET /api/v1/rooms/{id}/members` |
| Messages | `GET/POST /api/v1/rooms/{id}/messages` |
| WebSockets | `WS /api/v1/ws/rooms/{id}`, `WS /api/v1/ws/notifications` |
| Travel Planner | `POST /api/v1/travel/search`, `POST /api/v1/travel/share` |
| Watches | `POST /api/v1/watches/parse`, `GET/POST /api/v1/watches`, `GET/PATCH/DELETE /api/v1/watches/{id}`, `POST /api/v1/watches/{id}/pause`, `POST /api/v1/watches/{id}/resume` |
| Alerts | `GET /api/v1/alerts`, `GET /api/v1/alerts/{id}`, `POST /api/v1/alerts/{id}/vote`, `POST /api/v1/alerts/{id}/complete`, `GET /api/v1/alerts/{id}/share` |
| Votes | `GET /api/v1/alerts/{id}/votes` |
| Operations | `GET /api/v1/health`, protected internal check/brief/worker-status routes |

`GET /watches` and `GET /alerts` accept `room_id`; `GET /alerts` also accepts
`watch_id`. `GET /watches` accepts `status` and `watch_type`. Watch responses include
`latest_value` and up to 60 real history points for the UI charts.

---

## 7. Verification

```bash
cd backend
.venv/Scripts/python.exe -m compileall -q app scripts
.venv/Scripts/python.exe -m pytest -q

cd ../frontend
npx tsc --noEmit
npm run lint
npm run build
```

The backend test suite is offline by design: provider HTTP calls are mocked so tests do
not spend credits. Live rooms never fall back to simulated data; missing keys mean that
provider's checks fail or are reported as `unavailable` / `missing_key`, and the health
endpoint says so.

---

## 8. Production deployment (Render Blueprint) & checklist

Deploy both services reproducibly with [`render.yaml`](render.yaml) (Render Blueprint):

- **Backend (`edudivya-drusti`)**: `rootDir: backend`, `buildCommand: pip install -r requirements.txt`, `startCommand: uvicorn app.main:app --host 0.0.0.0 --port $PORT`, `healthCheckPath: /api/v1/health`.
- **Frontend (`divya-drusti`)**: `rootDir: frontend`, `buildCommand: npm install && npm run build`, `startCommand: npm run start`, `NEXT_PUBLIC_API_URL=https://edudivya-drusti.onrender.com`.
- **Production environment variables**: set `APP_ENV=production`, `FRONTEND_URL=https://divya-drusti.onrender.com`, a strong secret `INTERNAL_API_TOKEN`, `LLM_PROVIDER=disabled` (unless pointing at a reachable OpenAI-compatible endpoint; local Ollama URLs are automatically disabled in production), `SERPAPI_API_KEY`, `YOU_API_KEY`, `LYZR_ENABLED=true`, `LYZR_API_KEY`, `LYZR_AGENT_ID`, `BAND_ENABLED=true`, `BAND_SCOUT_AGENT_ID`, `BAND_SCOUT_API_KEY`, `BAND_VERIFIER_AGENT_ID`, `BAND_VERIFIER_API_KEY`, `BAND_ROOM_ID`, and `BAND_API_HOST=https://app.band.ai`.
- **Persistence**: attach a PostgreSQL database via `DATABASE_URL` (`render.yaml` provisions `divya-drishti-db`) or a Render persistent disk so SQLite survives redeploys. Startup migrations in `backend/app/core/database.py` add new columns forward-only on both SQLite and PostgreSQL.
- **Shared-workspace demo mode**: authentication was removed for frictionless hackathon judging (`workspace@divyadrishti.local`), so all visitors share the same workspace identity.
- Run one scheduler process (or move checks to a standalone worker) and use sticky sessions or a shared pub/sub broker if scaling WebSockets beyond one API instance.
- Put the API and frontend behind HTTPS/WSS and protect `/api/v1/internal/*` with `X-Internal-Token`.

## 9. Honest limitations

- No fake fallback data: if SerpApi, You.com, Google Maps, Amadeus, or Lyzr is down or
  unconfigured, the UI clearly marks that provider's status (`unavailable` / `missing_key`)
  and omits unavailable estimates rather than inventing fares, times, or booking links.
- Multi-mode travel covers providers configured via `SERPAPI_API_KEY`, optional
  `GOOGLE_MAPS_API_KEY`, and optional `AMADEUS_*`; direct Indian Railways / bus carrier
  APIs are not bundled without an official provider integration, and Divya Drishti never
  auto-purchases tickets.
- Government-job verification depends on the official domains in the rule and the
  provider results. It does not guarantee that a notice is currently open.
- Stock, flight, and travel fare data are informational, not financial or booking guarantees.
