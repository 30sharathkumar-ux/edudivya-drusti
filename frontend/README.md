# Divya Drishti — Frontend

Next.js app for **Divya Drishti**, a family/group search, monitoring, and multi-mode
travel planning assistant. It communicates with the FastAPI backend over REST and native
FastAPI WebSockets (`NEXT_PUBLIC_API_URL`) and has no in-browser demo or mock-data mode.

## Run

```bash
cp .env.example .env.local
npm install
npm run dev
```

`.env.local`:

```dotenv
# FastAPI backend origin (the client appends /api/v1 and derives ws:// / wss://)
NEXT_PUBLIC_API_URL=http://localhost:8000
```

All API keys and provider secrets live exclusively in `backend/.env` and are never
exposed to the browser.

## Key Features & Flow

1. **Open the app directly** from `/` into Overview (`/dashboard`) or Travel Planner (`/travel`) without any login or account setup.
2. **Overview (`/dashboard`)** shows active watches, latest alerts, pending votes, and rooms.
3. **Group Chat (`/chat/[id]`)** connects over native FastAPI WebSockets
   (`/api/v1/ws/rooms/{id}`) with automatic reconnect. Mention `@DivyaDrishti` (or type
   `Divya Drishti ...` / `@Nazar ...`) for live search results or to create a watch.
4. **Multi-Mode Travel Planner (`/travel`)** compares live flights, trains, buses, cabs,
   and mixed itineraries by cheapest, fastest, and best fit with plain-language
   tradeoffs, explicit provider booking links (never auto-booked), watch creation, and
   room sharing.
5. **Watches & Alerts (`/watches`, `/alerts`)** show real provider check history, live
   notifications (`/api/v1/ws/notifications`), **YES / NO / WAIT** group voting, and
   flight `BOOKED` completion.

See the repository root [README.md](../README.md) for full backend setup, environment
variables, seed commands, and API documentation.

## Checks

```bash
npx tsc --noEmit
npm run lint
npm run build
```
