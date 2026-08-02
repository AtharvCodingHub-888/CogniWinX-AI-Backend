# PIPELINE_ORCHESTRATION_FIX.md — Stages exist but nothing calls them in sequence

## Where this goes
Root of the **backend** folder only. This is the next fix after
`BACKEND_CONNECTION_FIX.md` — apply this second, now that the frontend and
backend can actually talk to each other.

## What's happening (in plain terms)

A document upload should trigger one continuous chain:

```
Upload → Parse → OCR/Whisper (if needed) → Clean → Chunk → Embed → Qdrant
       → Entity Extraction (Gemini) → Relationship Extraction → Neo4j
       → Analytics update → status: complete
```

Right now, only the first link fires. The document gets created and stored —
then nothing calls the next function. This happens for one of three reasons,
almost always:

1. There's no single orchestrator function that calls each stage in order —
   the stage functions exist separately but nothing wires them together.
2. There IS an orchestrator, but the upload endpoint never actually triggers
   it as a background task — it just saves the document and returns.
3. The orchestrator runs, but an exception in an early stage (often Parse or
   Embedding) is caught and silently logged, so the job never advances and
   never gets marked failed either — it just sits there forever looking like
   "processing" or "created."

## The exact prompt to paste to your coding assistant

Paste this verbatim, inside the backend folder:

```
Read PIPELINE_ORCHESTRATION_FIX.md.

Documents are being created and stored successfully, but nothing downstream
of storage is running — no chunks, no embeddings, no entities, no graph
writes. Do the following, in order, and report each result before moving on:

1. Find the upload endpoint's handler function. Show me exactly what it does
   after saving the document record — does it call a background task, a
   queue job, or does it just return a response? Quote the relevant code.

2. Find whether a single orchestrator function exists that calls, in
   sequence: parse -> OCR/Whisper (conditionally) -> clean -> standardize
   -> chunk -> embed -> write to Qdrant -> extract entities -> extract
   relationships -> write to Neo4j -> update analytics -> mark job
   "complete". If this function does NOT exist, or exists but is never
   called anywhere, tell me that explicitly.

3. If the orchestrator exists but isn't triggered: wire it so the upload
   endpoint schedules it as a background task (FastAPI BackgroundTasks, or
   a proper queue if one is already set up) immediately after the document
   record is created, so the HTTP response returns fast while the pipeline
   runs asynchronously.

4. If the orchestrator exists and IS triggered: wrap each individual stage
   in its own try/except. On any exception, do NOT silently log and
   continue — update the job's status to "failed", store which stage
   failed and the error message on the job record, and stop. A stuck job
   with no error is worse than a visibly failed one; the frontend needs to
   be able to show the real state.

5. After each stage succeeds, update the job's progress field (e.g.
   job.stage = "chunking", job.stage = "embedding", etc.) so the frontend
   can eventually show real progress instead of a single "processing" blob.

6. Once wired correctly, re-run the pipeline on one of the existing stuck
   documents (re-upload it or manually re-trigger its job) and report back
   the final counts: chunks created, entities extracted, relationships
   created, and whether Neo4j now shows nodes for that document.

Do not touch the frontend, auth, or CORS config in this pass — this is
strictly about making the existing pipeline stages actually get called in
sequence, one after another, with real failure visibility if one breaks.
```

## What "fixed" looks like

Re-upload one document. Watch its Analytics numbers move: chunks go from 0
to a real number within seconds to a couple minutes (depending on file size
and your embedding/LLM latency), entities and relationships follow shortly
after, and the Knowledge Graph page shows actual nodes for that document
without a page refresh trick. If a stage fails, the Documents table should
show that document as **failed**, not stuck forever looking like it's still
working — that distinction alone will save you hours of wondering whether to
keep waiting or start debugging.

## About the error you saw opening a document's detail view

I can't diagnose that one blind — it's a different endpoint than the ones
covered so far. When you hit it again: open DevTools → Network tab, click
into the document, and tell me (a) the exact status code of the request that
fires, and (b) the response body if there is one. That's the same two-minute
check as before — it'll tell us in one look whether it's the same
orchestration issue reaching that endpoint, or a separate bug in the
detail-view route itself.
