# Codex review — iyzico sandbox (round 4, final)

**Date:** 2026-12-21 · **Target:** `git diff 3da4af3..090471f`, `main..090471f` · `codex exec -s read-only`

## Round 3 findings

- **Callback received before stale failure evidence — CLOSED.** The callback sets `callback_received_at` while holding the request lock, and `_no_payment_evidence` rejects failure evidence once it is set. The new test covers a callback followed by a decline response; the paid-after-decline fixture also records the observed latest-attempt behavior.
- **Operator script safeguards — CLOSED.** It refuses while the page may still be paid, checks iyzico via retrieve, blocks a failed resolution when retrieve shows verified success unless `--iade-edildi` is supplied, requires a matching payment ID for success, and records the query summary in the audit entry.
- **Lost callback resolved during “pay” — CLOSED.** Initialization returns the settled success and license; the frontend displays success and refreshes requests.
- **Same-page payment note — CLOSED.** It now depends on `page_resumable`.
- **Expired request with payment in review — CLOSED.** The buyer panel displays a note for pending payments regardless of request status.
- **Failure email wording — CLOSED.** Review wording and retry guidance now reflect the outcome and request status.
- **5122 token/basket binding — OPEN by owner decision; rationale accepted.** The stored token is used in an authenticated retrieve request, paid tokens were observed returning signed SUCCESS even after expiry and after decline-then-success, and the callback guard prevents a returned payment from being declared unpaid. I accept this rationale for the sandbox integration and do **not** raise it as a new finding, as requested.

## Final review findings

No CRITICAL or MAJOR defects found in the reviewed changes. The callback marker is set before settlement under the row lock and committed with the result; successful pending settlement returns a usable success response. The operator safeguards, audit fields, buyer notes, and tests align with the fix log. I did not run tests.

VERDICT: PASS
