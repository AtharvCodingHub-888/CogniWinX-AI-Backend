# E2E_STABILIZATION_FIX.md — Upload broken, Graph page timeout, final real proof

## Where this goes
Backend root for Section 1 and 2. Frontend root for Section 3. Both for
Section 4 (the final joint test).

## Section 1 — Backend: confirm the JWT test was actually reverted

Do this FIRST, before anything else — it's the most likely cause of both
new symptoms, since both appeared right after the expiry test.

```
Confirm the current value of JWT_ACCESS_EXPIRES_IN in .env right now.
If it's still "30s" (left over from testing), set it back to "15m" and
restart the backend. Also confirm the rotated JWT_ACCESS_SECRET from
earlier is the one currently active — restart the backend fresh and
confirm no stale process is still running the old secret on the same
port.

Report the actual current value of JWT_ACCESS_EXPIRES_IN before doing
anything else in this file.
```

If this was the issue, re-test upload and the Knowledge Graph page right
away before moving to Section 2/3 — you may not need them.

## Section 2 — Backend: fix the ingestionStats timeout

```
Find the ingestion-stats endpoint (whatever analytics.service.ts's
ingestionStats() calls — likely GET /api/v1/analytics/ingestion-stats).

1. Time how long it actually takes to respond right now, with a real
   request (use /docs Swagger UI, click "Try it out"). Report the exact
   response time in milliseconds.

2. If it's slow (multiple seconds), find out why — is it doing a live
   COUNT-style aggregate query across all 4,306+ chunk records in
   Qdrant/Firestore on every single call, instead of a cheap stored
   counter that gets incremented on each ingestion? A full recount on
   every page load will only get slower as more documents are added —
   this needs to scale, not just work today.

3. Fix: maintain a running counter (documents, chunks, entities,
   relationships) that updates incrementally each time the pipeline
   completes a stage, rather than recomputing from scratch on every
   Analytics/Graph page load. Report the new response time after this
   change.
```

## Section 3 — Frontend: stop the Knowledge Graph page from depending on Analytics

```
Open app/workspace/knowledge-graph/page.tsx, specifically loadGraph()
around line 52. It currently calls ingestionStats() as part of loading
the graph — meaning if that one analytics call times out or fails, the
ENTIRE graph page breaks, even if the actual graph data itself would
have loaded fine.

Fix: decouple these. The graph page should fetch graph data (nodes/edges)
independently. If it also wants to show a stats summary, that call should
have its own try/catch and its own loading/error state — a failure in
the stats portion should show a small inline "stats unavailable" note,
not throw an uncaught error that blocks the whole page.

Also add a reasonable timeout (e.g. 10s) with a clear "taking longer than
expected, retry?" state instead of an unhandled console error — a timeout
should never surface as a raw thrown exception the user just sees as a
broken page.
```

## Section 4 — Fix upload, then run ONE real end-to-end test

If Section 1 didn't already fix upload, diagnose it the same way as
before — this pattern should be familiar by now:

```
Try uploading a small file. Open DevTools Network tab first. Report the
exact status code and response body of the upload request. If it's a
401, that confirms it's still auth-related — check the frontend's stored
token is valid post the JWT secret rotation (a token issued under the
OLD secret is now permanently invalid — if the frontend has one cached
from before the rotation, it needs to fully sign out and sign in fresh,
not just refresh).
```

Once upload works again, this is the test that actually proves
everything, end to end, for real — not descriptions, not old data:

```
1. Sign out completely, sign in fresh.
2. Upload one NEW small document (not "40 rules of love.pdf" again —
   use something small and different, a 1-2 page file, so this test
   runs fast and doesn't risk the Gemini quota again).
3. Watch it process. Report: does it reach "completed" with non-zero
   chunks AND non-zero entities this time (proving the Gemini batching
   fix actually works on a real run, not just in isolated testing)?
4. Open Knowledge Graph — does it load without error and show real
   nodes/edges for this document?
5. Open Analytics — do the numbers reflect this new document (documents
   count +1, chunks count up, entities now non-zero)?
6. Ask AI Chat one real question about this document's content. Does it
   answer with a citation pointing at this document?

Report the actual result of all 6 steps. This is the one test that
answers "is it actually done" — everything before this has been
individual pieces working in isolation.
```

## One honest note on "give me one file that solves all"

I understand the appeal, but I want to be straight with you: no single
file can guarantee that, because every fix so far has uncovered the next
real thing only once it was actually tested — not because the fixes were
wrong, but because that's what verifying software for real looks like.
This file gets you through the two new regressions and to one genuine,
complete, end-to-end proof. If step 6 above passes for real, with a real
answer and a real citation, that's the actual finish line — not a
percentage, an observed result.
