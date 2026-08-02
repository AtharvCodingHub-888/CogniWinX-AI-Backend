# WORKSPACE_FEATURES_FIX.md — Knowledge Graph, Live Analytics, Interactive Settings

## Where this goes
If you've set up the parent folder (`cogniwinx/` containing both `frontend/`
and `backend/`) as suggested earlier, put this at that parent root — all
three fixes below touch both sides. If not, put an identical copy in both
`frontend/` and `backend/` roots, same as the earlier fix files.

## Context
The pipeline now actually completes successfully once a document clears
OCR/embedding/extraction (confirmed in your last test — 390 chunks, 390
vectors, entities pending only on the Gemini quota issue). These three
sections should now work, but likely don't yet because they were built
against the old "always zero" backend state. Fix each independently — they
don't depend on each other.

---

## 1. Knowledge Graph — make the arrow graph actually render

### What "arrow graph" means here
A directed graph — nodes (entities) connected by edges (relationships) drawn
with arrowheads showing direction, e.g. `Vendor --uses--> Database`. This is
already the right visual for GraphRAG data and matches what ReactFlow (used
in the reference build) does natively with `MarkerType.ArrowClosed` on each
edge. You don't need a different library — you need the page to actually
fetch and render real data instead of showing the empty state.

### The prompt (backend half)
```
Open the graph endpoint the Knowledge Graph page calls (e.g.
GET /api/v1/graph/search or similar). Confirm:

1. Does it actually query Neo4j for real nodes/relationships, or does it
   return a hardcoded/empty placeholder? Quote the query function.
2. Does the response shape match what the frontend expects — specifically
   { "nodes": [{id, label, type}], "edges": [{id, source, target, label}] }
   or whatever shape the frontend's graph page actually parses? Confirm by
   reading both sides side by side, don't assume they match.
3. Run this query manually against a document that's fully completed
   (non-zero entities) and paste the raw JSON response here.
```

### The prompt (frontend half)
```
Open the Knowledge Graph page component. Confirm:

1. Does it fetch real graph data on page load (useEffect calling the graph
   endpoint), or does it only fetch on a manual search action? If entities
   exist but the page still shows empty on load, this is why — wire it to
   fetch automatically when the page mounts, not only on search.
2. Confirm ReactFlow edges are configured with
   markerEnd: { type: MarkerType.ArrowClosed } so relationships render
   with visible direction, not as plain unlabeled lines.
3. Confirm there's a genuine empty state ("No entities yet — upload a
   document to build your graph") distinct from a loading state and a
   real-zero state, so the page doesn't look broken while data is still
   arriving vs. genuinely having nothing yet.
4. Once a document with real entities exists, reload this page and confirm
   nodes and directed edges actually appear.
```

---

## 2. Analytics — live numbers, not static zeros

### The prompt (backend half)
```
Open the analytics endpoints (ingestion-stats, query-stats, or equivalent).
Confirm each metric is computed from a live query against the real data
source, not a cached/hardcoded value:

- Total Documents -> count from Firestore documents collection
- Total Chunks -> count from Qdrant (or sum of chunk counts stored per
  document in Firestore)
- Total Entities / Relationships -> count from Neo4j
- Total Queries / Avg Confidence / Avg Latency -> computed from a query
  log collection, updated each time /query is called

For each metric currently showing 0 in the UI, confirm whether it's zero
because the underlying data is genuinely zero right now (e.g. entities,
until the Gemini quota issue is resolved) or because the query itself is
wrong/pointed at the wrong collection. Quote the actual query for each
metric.
```

### The prompt (frontend half)
```
Open the Analytics page. Confirm it re-fetches on page load (not just once
at app startup and cached forever) — a user should see current numbers
every time they visit this page, not a stale snapshot from when the app
first loaded. If there's a reasonable case for auto-refresh (e.g. poll
every 30s while the page is open, since ingestion happens asynchronously
in the background), add it — but don't poll faster than every ~15-30s,
there's no need to hammer the backend for a dashboard metric.
```

---

## 3. Settings — make it actually persist, not just local state

### The prompt (backend half)
```
Confirm whether endpoints exist for: updating profile (name), updating
notification preferences, and saving/retrieving/deleting a user-provided
API key. If any of these don't exist yet, create them:

- PATCH /api/v1/users/me -> updates name, returns updated profile
- PATCH /api/v1/users/me/preferences -> updates notification/theme settings
- POST /api/v1/users/me/api-keys -> stores an encrypted API key
  (AES-256-GCM per PRD.md Section 6.14/10 — never store it in plaintext)
- DELETE /api/v1/users/me/api-keys/:id -> removes it
- GET should never return the raw key back in plaintext once stored —
  return a masked version (e.g. "sk-....a91f") so the UI can confirm a
  key exists without re-exposing the secret.
```

### The prompt (frontend half)
```
Open the Settings page. For each section (Profile, Security, Notifications,
API Keys), confirm the "Save" action actually calls the corresponding
backend endpoint and awaits a real response — not just setting local React
state and showing a fake success toast. After clicking Save, reload the
page from scratch and confirm the saved value is still there, fetched from
the backend, not just persisted in memory for the current session.
```

---

## Verify all three together

Once applied: reload the workspace fresh (hard refresh, not just navigating
between tabs), upload a document, let it complete, then check Knowledge
Graph shows real nodes/edges, Analytics numbers move up to match, and a
Settings change survives a full page reload. That's the actual bar — not
"looks right once," but "still right after a fresh reload."
