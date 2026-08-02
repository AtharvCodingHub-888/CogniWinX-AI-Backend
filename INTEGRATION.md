# INTEGRATION.md — CogniWinX AI Frontend ↔ Backend Integration Fix

> **Read this before changing any code.** The screenshots you sent contain the
> actual diagnosis — Section 1 below explains exactly what they prove. Don't
> start randomly touching CORS config or env files; do the two-minute
> diagnostic in Section 2 first, because it tells you which of the two repos
> the bug is actually in. Most "frontend works, backend works, but nothing
> connects" bugs are one specific, narrow mismatch — not a systemic problem —
> and guessing costs you the 5-hour loops you already described.

---

## 0. Where this file goes

You have two folders — `frontend/` and `backend/`. This file describes the
**contract between them**, so it doesn't belong to either one alone. Put it
at the root of whichever folder contains both, or — since you have two
separate folders — do this:

1. Save this exact file as `INTEGRATION.md` at the **root of the frontend
   repo** (not inside `app/` or `components/`) — this is the repo where the
   actual bug almost certainly lives, per the diagnosis below.
2. Save an identical copy as `INTEGRATION.md` at the **root of the backend
   repo** too, so both are visible to whichever AI assistant or developer is
   looking at either folder in isolation.
3. When you hand this to your coding assistant, open it **in the frontend
   repo first** and tell it explicitly: *"Read INTEGRATION.md, then read
   `lib/api.ts` (or wherever the fetch/axios calls live) and the Documents,
   Analytics, and Knowledge Graph pages. Fix the contract mismatch described
   in Section 3, don't rewrite unrelated code."* Scoping it this tightly is
   what prevents another multi-hour unproductive loop.

---

## 1. What your screenshots actually prove

This is the important part — read it before touching anything.

| Screen | What it shows | What it proves |
|---|---|---|
| Analytics (Image 5) | `Documents: 3`, `Chunks: 0`, `Entities: 0`, `Edges: 0`, `Total: 0` | The backend **received and stored 3 documents** — metadata write works. But nothing downstream of storage (chunking, embedding, entity extraction) has produced output for any of them. |
| Documents page (Image 3) | *"No documents found. Waiting for backend connection to sync corpus."* | This is the empty/error fallback text. It's showing even though Analytics proves 3 documents exist in the backend. **This page and the Analytics page are not seeing the same reality.** |
| Knowledge Graph (Image 4) | `Total Nodes: 0`, `Total Relationships: 0`, plus a red **"1 Issue"** badge visible in the corner | Consistent with Analytics — nothing has reached Neo4j. The visible error badge is a real signal your dev tools are already surfacing; don't ignore it, open it. |

**These three screens together tell you exactly two things are true:**

1. **The ingestion pipeline is stalling after the initial "store metadata" step**, on the backend side — this is why Chunks/Entities/Edges are all zero even though 3 documents were accepted. This is a **backend pipeline bug**, not a frontend integration bug — no amount of frontend fixing will make chunks appear if the backend never chunks them.
2. **The Documents page is failing to fetch, not just fetching an empty result.** If it were correctly calling the backend and getting back "3 documents, all still processing," a well-built empty state would say something like *"3 documents processing, none complete yet"* — not *"waiting for backend connection."* That specific phrase is what a frontend shows when the **fetch call itself fails or errors out** (network error, CORS block, 404, or a response-shape mismatch it can't parse) — not when it succeeds with zero results. **This part is the actual frontend↔backend integration bug**, and it's fixable in isolation from problem #1.

You have two separate problems wearing one costume. Fix them separately —
don't let debugging one convince you the other is also fixed.

---

## 2. The two-minute diagnostic (do this before editing code)

Open the Documents page in the browser, open DevTools → **Network tab**,
reload the page, and find the request to your documents endpoint (something
like `GET /documents` or `GET /api/v1/documents`). Look at three things:

1. **Does the request appear at all?**
   - **No request appears** → the frontend isn't even calling the backend.
     Go to Section 3.1 (env var / base URL bug).
2. **What's the HTTP status code?**
   - **Status is red / "CORS error" / "Failed" with no status code** → the
     browser blocked the request before it reached your backend. Go to
     Section 3.2 (CORS).
   - **401 or 403** → the request reached the backend but auth failed. Go to
     Section 3.3 (auth token not attached).
   - **404** → the frontend is calling a path the backend doesn't serve. Go
     to Section 3.4 (path mismatch).
   - **200 with a body** → the request *succeeded*. Click the response and
     look at the actual JSON. Go to Section 3.5 (response shape mismatch) —
     this is the most common "both sides work but nothing connects" cause.
3. Repeat the same check for the Knowledge Graph page's request to your
   graph endpoint. It's very likely the same root cause hits both pages,
   since both show the same symptom.

Do not skip this step. Which of Sections 3.1–3.5 applies determines a
completely different fix — editing the wrong side wastes hours, which is
exactly what already happened.

---

## 3. The Contract — and where each side breaks it

### 3.1 Base URL / env var mismatch
The frontend must call the backend at its actual running address. Check:
- `frontend/.env.local` — does `NEXT_PUBLIC_API_BASE_URL` (or whatever your
  variable is named) point at the backend's real host and port (e.g.
  `http://localhost:8000/api/v1` for a local FastAPI default), and **not**
  the frontend's own port? (Your browser URL bar in Image 5 shows the
  frontend itself running on port 5000 — if the API base URL is also set to
  5000, the frontend is silently calling itself, which returns Next.js's own
  404 page as HTML, not JSON, and every fetch call will fail to parse.)
- Next.js only exposes env vars prefixed `NEXT_PUBLIC_` to the browser. If
  your variable is missing that prefix, it's `undefined` on the client and
  every request silently goes to `undefined/documents`.
- After changing `.env.local`, you must **restart the Next.js dev server** —
  it does not hot-reload env changes.

**Fix:** confirm the backend's actual bound host/port (check the backend's
own startup log — FastAPI/uvicorn prints it), set `NEXT_PUBLIC_API_BASE_URL`
to that exact value including the `/api/v1` prefix if your routes use one,
restart both servers, re-run the Section 2 diagnostic.

### 3.2 CORS
FastAPI needs explicit CORS middleware or the browser blocks every request
from the frontend's origin, even if the backend works perfectly when tested
directly.

```python
# backend/src/app.py (or main.py)
from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5000"],  # your frontend's real origin — exact match, no trailing slash
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

**Common mistake:** using `allow_origins=["*"]` together with
`allow_credentials=True`. Browsers reject this combination outright — you
must list the exact origin(s) when credentials/auth headers are involved.

**Fix:** set `allow_origins` to your frontend's exact origin (protocol + host
+ port, e.g. `http://localhost:5000`), restart the backend, re-check Network
tab — a CORS failure disappears immediately once this is correct.

### 3.3 Auth token not attached
Per your own spec (`CogniWinX AI — Complete System Workflow`), every request
after login should carry the backend-issued JWT. If the frontend's fetch
wrapper isn't attaching `Authorization: Bearer <token>`, protected routes
return 401 and the frontend's error handling silently falls back to an empty
state — which matches exactly what Image 3 shows.

Checklist:
- Confirm the JWT is actually being stored client-side after login (check
  Application tab → wherever you're storing it — memory, cookie, or
  storage).
- Confirm your central fetch function (`lib/api.ts` or equivalent) reads that
  token and adds the header **on every call**, not just some.
- Confirm the token hasn't expired — a 15-minute access token from an idle
  tab will silently start failing.

**Fix:** add a `console.log` (temporarily) right before the fetch call
printing the outgoing headers, reload the Documents page, confirm the
`Authorization` header is actually present and non-empty. Remove the log once
confirmed.

### 3.4 Path mismatch
The frontend and backend must agree on the exact route path, including any
version prefix. A frontend calling `/documents` while the backend only
serves `/api/v1/documents` will 404 every time, and this is easy to introduce
when the two repos are built somewhat independently (which is exactly your
setup).

**Fix:** open the backend's route file and the frontend's API client
side-by-side and diff every path used. They must match exactly, including
trailing slashes if your framework treats them as distinct.

### 3.5 Response shape mismatch (the most likely single cause here)
This is the one most likely to explain *"both sides work individually but
nothing connects,"* because it produces a `200 OK` with a real JSON body —
so naive testing of each side in isolation looks fine, but the frontend
still can't use what it gets back.

The frontend's API layer expects a specific envelope shape, typically:
```json
{ "success": true, "data": [ ... ] }
```
and checks `res.success` before touching `res.data`. If your backend instead
returns a bare array, or wraps it as `{ "documents": [...] }`, or uses
`"status": "ok"` instead of `"success": true`, the frontend's check silently
fails and falls through to its empty/error state — again, exactly matching
Image 3's symptom with a 200 status code sitting quietly in the Network tab.

**Fix — pick one canonical shape and enforce it everywhere:**
```json
// Success
{ "success": true, "data": <resource or array> }

// Error
{ "success": false, "error": { "code": "STRING_CODE", "message": "Human readable" } }
```
Go through every backend endpoint the frontend calls (`/documents`,
`/analytics/*`, `/graph/search`, `/query`, `/documents/upload`) and confirm
each one returns exactly this shape — not "close to it." Then go through the
frontend's parsing of each of those calls and confirm it reads `res.data` in
the exact structure the backend actually sends (e.g., if `/documents` returns
`{ success: true, data: { documents: [...], total: 3 } }` but the frontend
expects `data` to be the array directly, that mismatch alone reproduces
every symptom in your screenshots).

---

## 4. The pipeline-stall bug (separate from integration — backend only)

Once Section 3 is fixed and the Documents/Knowledge Graph pages correctly
*reach* the backend, you'll likely still see `Chunks: 0`, `Entities: 0` for
your 3 existing documents, because — per Section 1 — this is a backend
pipeline problem, not a connectivity problem. Check, in this order:

1. Is your background job/worker (whatever runs the async ingestion pipeline
   after upload — a queue worker, `BackgroundTasks`, or a cron poller)
   actually running as a separate process, or does it only exist as code
   that's never invoked? This is the single most common reason "it stores
   the file but never chunks it."
2. Check the backend's own logs for the 3 existing document jobs — is there
   a swallowed exception partway through the pipeline (`Parse → OCR → Clean
   Text → Standardize → Chunk → Embedding → Qdrant → Entity Extraction →
   Neo4j`)? A `try/except` that logs and silently continues will produce
   exactly this symptom — job never marked failed, but also never completes
   any further stage.
3. Confirm Qdrant and Neo4j connection credentials are valid **at pipeline
   run time**, not just at server startup — a lazy-initialized client that
   fails silently on first real write will behave exactly like this.
4. Once fixed, re-upload one of the 3 stuck documents (or delete and
   re-upload) and watch Chunks/Entities move off zero before trusting the
   rest of the pipeline.

---

## 5. End-to-end verification checklist

Work through this in order. Don't consider integration "done" until every
line is checked against a real, freshly uploaded document — not the 3
already-stuck ones.

- [ ] `NEXT_PUBLIC_API_BASE_URL` points at the backend's real address, `.env.local` changes applied after a dev-server restart (Section 3.1)
- [ ] CORS allows the frontend's exact origin, credentials mode matches (Section 3.2)
- [ ] Every authenticated request carries a valid, non-expired `Authorization` header (Section 3.3)
- [ ] Every path called by the frontend exists exactly as written on the backend (Section 3.4)
- [ ] Every backend response the frontend consumes uses the same `{ success, data }` / `{ success, error }` envelope, and the frontend's parsing matches the actual nesting (Section 3.5)
- [ ] A freshly uploaded document reaches `status: "complete"` and shows non-zero chunks/entities in Analytics within a reasonable time (Section 4)
- [ ] The Documents page shows that same document without a page refresh needed (i.e. the upload success handler triggers a re-fetch or the list is polling)
- [ ] The Knowledge Graph page shows non-zero nodes/edges for that document
- [ ] AI Chat returns an answer with citations pointing at that document, plus a confidence score
- [ ] Settings → Profile save round-trips through the backend (reload the page after saving and confirm the value persisted server-side, not just in local component state)

Once every box is checked against a document you uploaded *after* applying
these fixes — not the 3 already sitting stalled — integration is genuinely
done, not just quiet.
