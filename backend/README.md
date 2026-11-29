# Divya Drishti — Backend

An AI-powered search, monitoring, and multi-mode travel planning backend built with
FastAPI. One-time questions return current, cited **SerpApi** results with optional
**You.com** research summaries. Explicit watch requests become validated rules checked
on a schedule, with alerts saved to the database and pushed in real time over native
FastAPI WebSockets (`WS /api/v1/ws/rooms/{room_id}` and
`WS /api/v1/ws/notifications`) for **YES / NO / WAIT** votes.

`../frontend` is the Next.js frontend. The repository root `README.md` has the full
end-to-end setup and flow, including the two-room seed command.

---

## Contents

- [How it works](#how-it-works)
- [Quickstart](#quickstart)
- [Configuration](#configuration)
- [Natural-language parser](#natural-language-parser)
- [Provider integrations (verified contracts)](#provider-integrations-verified-contracts)
- [Multi-mode travel planner](#multi-mode-travel-planner)
- [Monitoring lifecycle](#monitoring-lifecycle)
- [Alerts and voting](#alerts-and-voting)
- [API routes](#api-routes)
- [Security](#security)
- [Tests](#tests)
- [Project layout](#project-layout)

---

## How it works

```
Room chat (@DivyaDrishti / Divya Drishti / @Nazar)
        │  REST POST /messages + WebSocket WS /ws/rooms/{room_id}
        ▼
FastAPI backend ──► one-time question ──► Ollama refines query ──► SerpApi + You.com
        │                                                         │ results + sources
        ├── explicit watch ──► parser ──► validated Watch          └── room broadcast
        │                                    │
        │                 APScheduler checks │
        │                                    ▼
        │                             SerpApi providers
        │                                    │
        │                  You.com / optional Lyzr + BAND verification
        │                                    ▼
        │               Alert ──► WebSocket broadcast ──► votes / completion
        │
        └── /travel/search ──► Flights / Transit / Driving / Mixed ──► ranked options
```

---

## Quickstart

Requires Python 3.11+.

```bash
cd backend
python -m venv .venv
source .venv/Scripts/activate      # Windows (bash). Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env               # add SerpApi / You.com / optional travel, Lyzr, BAND keys

# Parser LLM (default: local Ollama, no API key needed)
ollama serve
ollama pull llama3.2:3b

.venv/Scripts/python.exe -m uvicorn app.main:app --reload --port 8000
```

- Interactive API docs: <http://localhost:8000/docs>
- Health: <http://localhost:8000/api/v1/health>
- SQLite database: `backend/nazar.db` (created on startup)

The scheduler starts with the API process (`SCHEDULER_ENABLED=true`), so monitoring
continues when users close their browsers.

Mention `@DivyaDrishti` (or `Divya Drishti` / `@Nazar`) for an immediate web or shopping
search, such as `@DivyaDrishti phones under 60000`. Use explicit terms such as `watch`,
`track`, `alert`, or `nazar rakho` when you want an ongoing monitor instead. Searches
include source links and a preference question so a short reply (for example,
`Samsung`) can narrow the results.

### Minimal flow with curl

```bash
# 1. Register (returns a JWT)
curl -s -X POST http://localhost:8000/api/v1/auth/register \
  -H 'Content-Type: application/json' \
  -d '{"name":"Asha","email":"asha@example.com","password":"password123"}'

TOKEN="<access_token from the response>"
AUTH="Authorization: Bearer $TOKEN"

# 2. Create a room
curl -s -X POST http://localhost:8000/api/v1/rooms \
  -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"name":"Family"}'

# 3. Preview parsing, then create the watch
curl -s -X POST http://localhost:8000/api/v1/watches/parse \
  -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"text":"@DivyaDrishti Bangalore se Patna 30 Nov 2027 flight 6000 se kam ho toh batao"}'

curl -s -X POST http://localhost:8000/api/v1/watches \
  -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{
    "room_id": 1,
    "watch_type": "flight",
    "rule": {
      "origin": "BLR", "destination": "PAT",
      "travel_date": "2027-11-30", "condition": "below",
      "target_price": 6000, "currency": "INR"
    }
  }'

# 4. Run the watch immediately instead of waiting for the scheduler
curl -s -X POST http://localhost:8000/api/v1/internal/watches/1/check

# 5. Inspect alerts and vote
curl -s "http://localhost:8000/api/v1/alerts?room_id=1" -H "$AUTH"
curl -s -X POST http://localhost:8000/api/v1/alerts/1/vote \
  -H "$AUTH" -H 'Content-Type: application/json' -d '{"choice":"yes"}'
```

---

## Configuration

All secrets come from environment variables / `.env`; nothing is hardcoded.

| Variable | Purpose | Default |
|---|---|---|
| `APP_ENV` | `development` / `production` | `development` |
| `SECRET_KEY` | JWT signing key (change in production) | insecure dev value |
| `DATABASE_URL` | SQLAlchemy URL | `sqlite:///./nazar.db` |
| `SERPAPI_API_KEY` | Live flights, maps directions, stocks, search, news & jobs | empty |
| `YOU_API_KEY` | Research + Finance Research summaries | empty |
| `GOOGLE_MAPS_API_KEY` | Optional Google Maps Routes API (`computeRoutes`) | empty |
| `AMADEUS_CLIENT_ID` | Optional Amadeus Self-Service API client ID | empty |
| `AMADEUS_CLIENT_SECRET` | Optional Amadeus Self-Service API client secret | empty |
| `AMADEUS_ENV` | `test` or `production` for Amadeus API host | `test` |
| `LLM_PROVIDER` | `auto`, `ollama`, or `openai` | `auto` (Ollama when no OpenAI key) |
| `LLM_BASE_URL` | Ollama or OpenAI-compatible base URL | `http://localhost:11434` |
| `LLM_MODEL` / `LLM_OLLAMA_MODEL` | Chat model; OpenAI names auto-remap for Ollama | `llama3.2:3b` |
| `LLM_API_KEY` | Required for OpenAI-compatible providers; optional for Ollama | empty |
| `FRONTEND_URL` | Invite, share and alert deep links | `http://localhost:3000` |
| `SCHEDULER_ENABLED` | Start APScheduler in-process | `true` |
| `WATCH_INTERVAL_MINUTES` | Default check interval | `30` |
| `MAX_ALERTS_PER_WATCH_PER_DAY` | Daily cap per watch | `1` |
| `MORNING_BRIEF_ENABLED` | Daily group brief | `true` |
| `MORNING_BRIEF_HOUR_UTC` | Brief hour (UTC) | `1` |
| `BRIEF_LANGUAGE` | `en` or `hi` | `en` |
| `RATE_LIMIT_PER_MINUTE` | Per-IP API limit | `120` |
| `INTERNAL_API_TOKEN` | `X-Internal-Token` for `/internal/*` | empty (open in dev) |
| `LYZR_ENABLED` | Enable Lyzr structured verification (`true`/`false`) | `false` |
| `LYZR_API_KEY` | Lyzr Enterprise API key | empty |
| `LYZR_AGENT_ID` | Lyzr Agent ID | empty |
| `LYZR_AGENT_URL` | Optional Lyzr chat endpoint URL | empty |
| `BAND_ENABLED` | Enable BAND Scout→Verifier room collaboration | `false` |
| `BAND_SCOUT_AGENT_ID` / `BAND_SCOUT_API_KEY` | BAND Scout agent credentials | empty |
| `BAND_VERIFIER_AGENT_ID` / `BAND_VERIFIER_API_KEY` | BAND Verifier agent credentials | empty |
| `BAND_ROOM_ID` | BAND collaboration room ID | empty |
| `BAND_API_HOST` / `BAND_WS_HOST` | BAND REST & WebSocket hosts | `https://api.band.ai` / `wss://api.band.ai` |

The parser is deterministic for common English/Hinglish/Hindi phrasings; Ollama is used
only for ambiguous messages. Local Ollama needs no API key. Set `LLM_PROVIDER=openai`
plus `LLM_API_KEY` for a hosted OpenAI-compatible model. If the LLM is unreachable, the
parser falls back to a follow-up question instead of inventing a rule.

---

## Natural-language parser

`app/services/parser_service.py`:

1. Normalizes text (Devanagari digits, whitespace, `@DivyaDrishti` / `@Nazar` mention).
2. Classifies the watch type (`flight`, `stock`, `job_notification`).
3. Extracts airports/cities, dates, prices, percentages and comparison direction.
4. Resolves dates against **today**: an explicit day/month that has passed rolls to
   next year (`4 Nov` on 21 Nov → next 4 Nov), while an explicit year is respected.
5. Validates with Pydantic (`app/schemas/watch.py`) before anything is saved.
6. If a required field is missing, returns `missing_fields` + a follow-up question.
7. Falls back to a local Ollama model (native `/api/chat`, JSON format) or an
   OpenAI-compatible endpoint only when deterministic extraction is incomplete or
   invalid. Deterministically extracted airports, dates, prices, symbols and keywords
   always override LLM output, LLM-only values must be evidenced in the message, and the
   final rule is validated with Pydantic again.

Examples (with today = 2026-11-21):

| Message | Result |
|---|---|
| `@DivyaDrishti Bangalore se Patna 4 Nov ka flight 6000 se kam ho toh batao.` | flight, `BLR`→`PAT`, `2027-11-04`, `below`, `6000`, `INR` |
| `@DivyaDrishti Bangalore se Patna 30 Nov flight 6000 se kam` | flight, `2026-11-30` |
| `@DivyaDrishti Tata Motors 5% gir jaye toh batao` | stock, `TATAMOTORS`, `absolute_change_greater_than`, `5%`, `down` |
| `@DivyaDrishti SSC CGL notification aaye toh batao` | job, keywords `["SSC CGL"]`, official SSC domains |
| `Patna flight ka price batao` | follow-up: origin, destination, target price required |

Rule shapes are enforced by `FlightRule`, `StockRule`, `JobRule`; unknown keys are
rejected (`extra="forbid"`), flight dates cannot be in the past, and stock conditions
require either `threshold_percent` or `target_price`.

---

## Provider integrations (verified contracts)

Documentation was checked before implementing (21 Nov 2026).

### SerpApi — primary monitoring engine

Central client: `app/integrations/serpapi_client.py` (httpx, 3 attempts with exponential
backoff, 429/5xx retry, 10-minute TTL cache for identical queries, `no_cache` never
forced). All responses are real provider payloads; nothing is fabricated.

- **Flights** — `engine=google_flights`, `departure_id`, `arrival_id`, `outbound_date`,
  `type=2` (one-way) or `type=1` with `return_date`, `currency`, `travel_class`,
  `adults`, `hl=en`, `gl=in`. The lowest `best_flights`/`other_flights` price is used;
  `price_insights.lowest_price` is only a fallback when no itinerary price is present.
  Source: <https://serpapi.com/google-flights-api>
- **Stocks** — `engine=google_finance`, `q=<SYMBOL>:NSE` then `:BSE` when the exchange
  is  not specified. The exchange identifier is accepted only when the live response
  returns a usable `summary`. Percentage movement comes from
  `summary.price_movement`; previous close comes from `knowledge_graph.key_stats` when
  Google provides it, otherwise it is derived arithmetically from the live day-change
  value (`price ± |movement.value|`) and flagged via `previous_close_source`. The
  comparison baseline is explicitly **previous close**.
  Source: <https://serpapi.com/google-finance-api>
- **Government jobs** — `engine=google` + `engine=google_news`, restricted with
  `site:` clauses to official domains (`ssc.gov.in`, `ibps.in`, `rrbcdg.gov.in`,
  `upsc.gov.in`, etc.). Search uses `tbs=qdr:y` and drops official home pages as well as
  results that do not contain the watch keywords, so years-old PDFs and generic pages do
  not create alerts. Google News is queried without `so` (SerpApi rejects `q` + `so`
  together). An official result is marked `verified` only when the SerpApi **Extract
  API** (`engine=extract`) returns page content matching the watch keywords; otherwise
  it is `unverified`, and mismatching content is `flagged`. Search presence alone never
  verifies a notice. PDF notices may not be extractable and therefore remain
  `unverified`. Sources:
  <https://serpapi.com/google-news-api>, <https://serpapi.com/extract-api>

### You.com — explanation and verification only

`app/integrations/you_client.py`, `X-API-Key` header:

- Research: `POST https://api.you.com/v1/research` with `input`, `research_effort`,
  optional `source_control.include_domains`. Used for flights (lite), job notice
  verification (lite, restricted to official domains) and general explanations.
- Finance Research: `POST https://api.you.com/v1/finance_research` with `input` and
  `research_effort` (`deep`; this API has no lite tier). Used only for stock triggers.
- SerpApi supplies numbers; You.com supplies context and citations. Returned
  `output.content` and `output.sources[*].url/title` are stored and shown.
- **Cost control:** You.com is called only after a threshold crossing or a new notice,
  never on every scheduler run. If it fails, the alert is still created with verified
  raw data and an explicit "research explanation unavailable" note.

Docs: <https://you.com/docs/guides/research>,
<https://you.com/docs/guides/finance-research>

### Native FastAPI WebSockets — real-time group messaging & alerts

`app/api/ws.py` + `app/services/ws_manager.py`:

- `WS /api/v1/ws/rooms/{room_id}?token=<jwt>` — authenticates the JWT and verifies
  room membership before accepting the socket. Broadcasts new text messages, bot replies,
  alerts, vote updates, travel shares, and typing/presence events to connected room
  members.
- `WS /api/v1/ws/notifications?token=<jwt>` — account-wide socket pushing live alerts and
  morning-brief notifications across all rooms the user belongs to.
- Incoming chat text (`{"type": "message", "message_text": "..."}`) is persisted to the
  database, processed by `bot_service`, and broadcast to the room identically to `POST /rooms/{id}/messages`.

### Multi-mode travel planner

`app/api/travel.py` + `app/services/travel_service.py` + `app/integrations/travel_providers.py`:

- Compares **flights** (SerpApi Google Flights and optional Amadeus Flight Offers),
  **trains** & **buses** (SerpApi Google Maps Directions and optional Google Maps Routes
  API `computeRoutes`), **cabs / local transfers**, and **mixed itineraries** (e.g.
  train/flight + local cab leg).
- Normalizes results with mode, provider, route, departure/arrival times, fare/currency,
  duration, stops/transfers, retrieval timestamp, and explicit external booking links.
- Ranks cheapest, fastest, and best-fit options with plain-language tradeoffs, validates
  optional Lyzr explanations against provider numbers, and supports sharing to rooms
  (and optional BAND handoff) via `POST /api/v1/travel/share`.

### Optional Lyzr & BAND integrations

- `app/integrations/lyzr_client.py` verifies threshold-based watch changes and
  multi-mode travel itinerary fit when `LYZR_ENABLED=true`.
- `app/integrations/band_client.py` + `app/workers/band_listener.py` post candidate
  watch changes, verification outcomes, and travel findings to a BAND room when
  `BAND_ENABLED=true`.

---

## Monitoring lifecycle

`app/services/monitoring_service.py` + `app/workers/`:

1. APScheduler runs every `WATCH_INTERVAL_MINUTES` (default 30) with
   `max_instances=1` and coalescing; an in-process in-flight set also prevents
   concurrent duplicate checks.
2. Due, active watches are selected (batch limit, default 20).
3. The matching provider fetches a live observation.
4. The observation is normalized and saved to `watch_history`.
5. The condition is evaluated against the **previous** observation. An alert is only
   eligible on a *new crossing* (not while it remains true) or a *new unique notice*.
6. Duplicate suppression: unique `(watch_id, event_key)` and a daily cap
   (`MAX_ALERTS_PER_WATCH_PER_DAY`, default 1).
7. You.com (and optional Lyzr/BAND verification) runs only for a qualifying trigger.
8. The alert is saved and broadcast over native WebSockets to connected room members
   and account notification streams.
9. Provider failures are logged and rescheduled; one failing watch never stops the run.
10. Timestamps are stored as naive UTC and emitted with a `Z` suffix.

Flights: round-trip watches use the initial Google Flights response (outbound
itineraries). Fetching return legs would need a second `departure_token` request and is
not part of the MVP.

---

## Alerts and voting

Alert card payload (`build_alert_payload`):

```json
{
  "type": "flight_alert",
  "alert_id": 12,
  "room_id": 1,
  "watch_id": 3,
  "title": "Flight fare dropped: BLR → PAT (₹5,640)",
  "current_value": 5640,
  "target_value": 6000,
  "currency": "INR",
  "explanation": "Research-backed explanation with citations.",
  "sources": [{"url": "https://...", "title": "..."}],
  "verification_status": "not_applicable",
  "actions": ["yes", "no", "wait"],
  "share_url": "http://localhost:3000/alerts/12"
}
```

Stock alerts also include `disclaimer: "Information only, not financial advice."`;
job alerts include organization/keywords and `verification_status` of
`verified` / `unverified` / `flagged`.

Voting:

- One vote per member per alert; voting again **updates** the existing vote.
- Tallies return yes/no/wait, total votes, total members, per-user votes and `my_vote`.
- Chat shortcuts: `1/yes/haan`, `2/no/nahi`, `3/wait/ruk` (only applied to the most
  recent alert in that room, within 7 days).
- `BOOKED` (or `POST /alerts/{id}/complete`) marks the watch `completed`, records
  `booked_by_id` and `completed_at`, clears `next_check_at`, notifies the group and stops
  all future checks.
- WhatsApp sharing uses click-to-chat URLs only (`https://wa.me/?text=...`) for invites
  and alerts; the WhatsApp Business API is intentionally not integrated.

Morning brief (`app/workers/morning_brief.py`) summarises active watches, last-24h
changes, verified job notices, pending decisions and recent alerts in English or Hindi,
then saves and broadcasts it to each room over native WebSockets.

---

## API routes

All HTTP routes are under `/api/v1` and require a Bearer JWT except register/login and
health. WebSocket endpoints authenticate via `?token=<jwt>` (or `Authorization: Bearer`).

| Method | Path | Notes |
|---|---|---|
| POST | `/auth/register` | Returns JWT + user (409 on duplicate email) |
| POST | `/auth/login` | Returns JWT + user |
| GET | `/auth/me` | Current user |
| POST | `/rooms` | Create room and owner membership |
| GET | `/rooms` | Rooms the caller belongs to |
| GET | `/rooms/{id}` | Room detail (member only) |
| POST | `/rooms/{id}/invite` | Invite code, invite URL, WhatsApp share URL |
| POST | `/rooms/join/{code}` | Join by invite code (idempotent) |
| GET | `/rooms/{id}/members` | Members (member only) |
| GET | `/rooms/{id}/messages` | Message history (member only) |
| POST | `/rooms/{id}/messages` | Store message; runs assistant if mentioned; broadcasts on WS |
| WS | `/ws/rooms/{id}` | Live room messages, alerts, votes, travel shares & typing |
| WS | `/ws/notifications` | Account-wide live alert notifications |
| POST | `/travel/search` | Search & compare flights, trains, buses, cabs & mixed itineraries |
| POST | `/travel/share` | Share normalized travel option to a room (and optional BAND room) |
| POST | `/watches/parse` | Message → validated rule / follow-up |
| POST | `/watches` | Create watch (`room_id` in body or query) |
| GET | `/watches` | List watches; optional `room_id`, `status`, `watch_type` (account-wide without `room_id`) |
| GET | `/watches/{id}` | Watch detail (member only) |
| PATCH | `/watches/{id}` | Update rule and/or interval |
| POST | `/watches/{id}/pause` | Pause checks |
| POST | `/watches/{id}/resume` | Resume checks |
| DELETE | `/watches/{id}` | Delete watch and its history/alerts |
| GET | `/alerts` | Alerts with vote tallies; optional `room_id`, `watch_id` (account-wide without `room_id`) |
| GET | `/alerts/{id}` | Alert detail with payload |
| POST | `/alerts/{id}/vote` | `{"choice":"yes"\|"no"\|"wait"}` |
| GET | `/alerts/{id}/votes` | Vote tally |
| POST | `/alerts/{id}/complete` | Mark BOOKED, stop the watch (body optional) |
| GET | `/alerts/{id}/share` | Short summary + WhatsApp share URL |
| GET | `/health` | DB, provider configuration and scheduler status |
| GET | `/internal/workers/status` | Scheduler jobs + in-flight count |
| POST | `/internal/watches/{id}/check` | Force a check (manual/internal) |
| POST | `/internal/morning-brief` | Send the brief now |

`/internal/*` requires `X-Internal-Token` when `INTERNAL_API_TOKEN` is set, and is
refused in production without a token.

---

## Security

- PBKDF2-HMAC-SHA256 password hashing (260k iterations, per-password salt).
- JWT bearer auth with expiry; no secrets or hashes are ever returned.
- Room-level authorization on HTTP and WebSocket connections — non-members are rejected
  (`403`/`404` or WebSocket close code `4403`).
- Secure random invite codes (8 chars from a 32-char alphabet).
- Input validation everywhere via Pydantic (rule unions, dates, percentages, IATA codes,
  travel itineraries).
- Per-IP sliding-window rate limiting on auth and parsing routes, with a configurable
  global default.
- Provider timeouts, retries with backoff, and graceful degradation.
- CORS restricted to `FRONTEND_URL` (plus localhost in development).
- Production startup refuses a default or short `SECRET_KEY` and warns on unsafe
  deployment settings.
- SQLite runs in WAL mode with a busy timeout, and startup migrations keep existing
  databases compatible.
- There is no runtime demo or mock data path: every observation comes from a live
  provider, and unavailable providers surface clearly as `unavailable` / `missing_key`,
  never fake values.

---

## Tests

```bash
cd backend
.venv/Scripts/python.exe -m pytest -q
```

Coverage highlights (all provider calls mocked; no network):

- Hinglish/English rule parsing (`@DivyaDrishti` & `@Nazar`), date roll-over, follow-ups
- Native WebSocket room membership authorization, persistence, and real-time broadcasts
- Multi-mode travel search normalization, mixed itineraries, cheapest/fastest/best-fit
  scoring, unavailable-provider reporting, Lyzr verification, and room sharing
- Flight lowest-fare normalization + below/above comparison
- Stock percentage movement, previous-close baseline, NSE→BSE resolution
- Job notice deduplication, official-domain filtering, page verification and
  `flagged`/`unverified` outcomes
- New-crossing detection, no repeat alerts while true, daily cap, job dedup
- Provider failure handling without crashing or alerting
- Ollama native `/api/chat` request shape, OpenAI-model remapping, and graceful fallback
- Vote creation, vote updates, tally and non-member rejection
- Room-level authorization for rooms, watches, alerts and deletes
- Health endpoint never exposing keys

---

## Project layout

```
backend/
  app/
    main.py                 # FastAPI app, health, internal endpoints
    api/                    # auth, rooms, messages, ws, travel, watches, alerts, votes
    core/                   # config, database, security
    models/                 # User, Room, RoomMember, Watch, WatchHistory, Alert, Vote, Message
    schemas/                # auth, room, travel, watch rules, alert, vote
    services/               # parser, watch, monitoring, alert, voting, room, bot, travel, ws_manager, auth
    integrations/           # serpapi, flight, stock, jobs, you, travel_providers, lyzr, band
    workers/                # scheduler, watch_worker, morning_brief, band_listener
    utils/                  # normalization, deduplication, validators
  tests/
  requirements.txt
  .env.example
  README.md
```
