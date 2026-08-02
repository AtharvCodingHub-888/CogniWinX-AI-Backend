# AUTH_SESSION_FIX.md — Stale token causing Unauthorized + intermittent sign-in

## Where this goes
Frontend root for Section 1, backend root for Section 2. **No UI/UX
changes** — every fix below is logic only. Don't touch layout, colors,
copy, or component structure. Tell your assistant this explicitly when you
paste the prompts.

## Why "it worked yesterday" is the important clue

Nothing about connectivity changed (we already proved the backend URL/CORS
config is correct). What's different between yesterday and today is
**time** — and the most common thing that breaks purely with time is an
expired or stale token:
- Your access JWT is short-lived (15 minutes, per your own spec) — that's
  normal and expected to expire constantly. The system is supposed to
  silently refresh it. If refresh isn't wired correctly, every session
  older than 15 minutes starts failing with 401 — which matches
  "Documents worked yesterday, Unauthorized today."
- If the backend was restarted at any point with a different
  `JWT_ACCESS_SECRET` (even accidentally, e.g. `.env` regenerated), every
  token issued before that restart becomes permanently invalid — no amount
  of retrying with the old token will ever work, only a fresh sign-in
  will.
- The intermittent stuck/failed sign-in is likely a **separate**
  symptom of the same root cause: if the frontend is trying to validate or
  refresh using an old stored token before even attempting a fresh login,
  that stale-token check can itself be what's hanging or erroring out.

## Section 1 — Frontend: fix the token lifecycle (no UI changes)

```
Do NOT change any UI, layout, colors, or copy. This is logic only.

1. Find where the JWT is stored after sign-in (memory, localStorage,
   cookie — whatever it is). Confirm: is there an expiry timestamp stored
   alongside the token? If not, add one, set from the token's actual
   expiry (15 min from issue).

2. Find the central fetch/API function. Before every authenticated
   request, check: is the stored token expired or about to expire (e.g.
   within 60 seconds)? If so, attempt a silent refresh BEFORE making the
   request, not after it fails.

3. On any 401 response from the backend (regardless of the refresh
   check above catching it), do this exactly: clear the stored token
   completely, then attempt exactly one silent refresh. If refresh
   succeeds, retry the original request once. If refresh fails, clear
   the session fully and route to Sign In — do not leave the user
   sitting on a page showing "Unauthorized" with a stored dead token
   still present, since that's what's causing the stuck/repeating
   failures.

4. Confirm the "Try again" button on the Documents page (and any
   equivalent elsewhere) actually triggers this same refresh-or-reauth
   flow — not just a plain re-fetch using the same already-invalid
   token, which would just show the same error again.

Report back: is there currently a refresh flow at all, or is this the
first time one's being added? That tells us whether yesterday's session
was ever actually resilient to token expiry, or got lucky by staying
under 15 minutes each time.
```

## Section 2 — Backend: confirm expired vs. invalid are distinguishable

```
Do NOT change any endpoints' behavior for valid requests — logic only for
the 401 path.

1. Confirm the JWT verification middleware returns a distinct error code
   for "token expired" (TOKEN_EXPIRED) versus "token invalid/signature
   mismatch" (TOKEN_INVALID) — per the Error Codes table in PRD.md
   Section 9. The frontend needs to tell these apart: expired means
   "try refreshing," invalid means "the secret changed or this token is
   garbage, force a full re-login."

2. Confirm JWT_ACCESS_SECRET has not changed since earlier testing
   sessions today — check whether .env was edited/regenerated recently.
   If it was, that alone explains why any token issued before the change
   is now permanently rejected, and no frontend fix will help old
   sessions — only a fresh sign-in will.

3. Confirm the refresh endpoint (whatever issues a new access token)
   actually works when called with a valid, non-expired refresh
   credential — test it directly via Swagger (/docs) with a real
   session, not just by reading the code.
```

## What "fixed" looks like

Sign in fresh right now. Use the app normally for more than 15 minutes
without touching anything auth-related. Documents, Analytics, and every
other authenticated page should keep working the whole time, with no
visible interruption — the token refresh should happen silently in the
background. If a 401 ever does happen (e.g. backend restarted), the app
should cleanly drop you back to Sign In instead of showing a page stuck
on "Unauthorized."

## One immediate thing to try before any code changes

Fully sign out (or clear the site's local storage/cookies for this app in
DevTools → Application tab), then sign in completely fresh. If Documents
loads correctly right after a clean fresh sign-in, that alone confirms the
diagnosis — the problem was a stale token, not a new bug — and Section 1
is what prevents it from happening again after 15 minutes, rather than
something being freshly broken today.
