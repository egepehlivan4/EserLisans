# Brutally Honest Review — iyzico sandbox (round 2)

**Date:** 2026-12-21
**Target:** `git diff 20dae7f..57e29ae` (fixes) and `main..57e29ae`
**Type:** code
**Verdict:** REVISE
**Coverage:** checked 21 functions + 14 new/changed tests, migration, README/EKSIKLER diff. Not checked: live iyzico behaviour (BLOCKED).
**Open list:** BHR-M1 (stale path) — r1; BHR-M3 (live fixture, BLOCKED) — r1; R2-M1 stale fallback — r2; R2-M2 held state has no exit — r2

## Prior findings
- BHR-M1 — OPEN: 4 of 5 instances fixed. The stale path (payments_iyzico.py:232-234) still writes FAILED for any response other than a signed SUCCESS.
- BHR-M2 — CLOSED (the stale remainder moves to R2-M1)
- BHR-M3 — OPEN (BLOCKED: needs a live signed fixture)
- Codex-M1 — CLOSED
- Codex-M2 — CLOSED (`EL-ODEME-<payment id>`)

## Findings

### MAJOR
- **payments_iyzico.py:229-234 + iyzico_client.py:163-172** (class: a payment that was captured, or could still be captured, is written as FAILED; origin: prior)
  - Instances:
    - (1) Stale and not a signed SUCCESS → FAILED, with the reason taken from an unsigned errorCode.
    - (2) The HTTP status code is never checked, so a 4xx/5xx reply with a JSON body is treated as a provider answer.
    - (3) The daily reconcile almost always sees stale tokens.
  - Fix: on non-2xx, raise `IyzicoUnavailable`. On a stale token, write FAILED only with positive evidence: a signed non-SUCCESS result, or an errorCode on an explicit "no payment exists" allow-list. Hold everything else. Add tests.
- **payments_iyzico.py:151-167, :315-324; licensing.py:945; README.md:137-139** (class: a held payment has no exit; origin: fix-text)
  - Instances:
    - (1) Verification mismatch or unpayable request → after 35 min, every initialize returns 409 with a false "birkaç dakika sonra" message.
    - (2) The request stays awaiting_payment forever.
    - (3) Within 35 min, `_hold`, fraud 0 and 3DS states return the page URL of a token that is already paid or in progress.
    - (4) There is no operator path and no documentation.
    - (5) Switching ODEME_SAGLAYICI to simulasyon freezes the pending rows.
  - Fix: split the outcome into "odenmedi" and "inceleme". Return a page URL only for odenmedi; inceleme returns 409 with an accurate message. Add an operator path (admin endpoint or runbook) and document it in the README.

### MINOR / NIT
- MINOR `_hold` writes an audit row and a CRITICAL log on every daily run and every click → write once.
- MINOR Resume can return an expired page (30-35 min; same-key replay has no age check) → PAGE_VALID_FOR 25 min.
- MINOR tamper is applied after signing, so the binding checks are never tested on their own → sign after tampering.
- MINOR The isolation test has only one payment → use 2 payments: the first raises, the second settles.
- NIT BuyerPanel calls loadRequests twice on return; a load error gets overwritten.

## Blocked
- owner | One sandbox payment with card 5528790000000008, saved as a signed retrieve fixture | closes BHR-M3
- owner | Retrieve a declined-card token: is it signed? Can the token be paid again after the callback? | `_failure_verified`, resume
- owner | Retrieve a paid token after expiry, and record the errorCode for an unpaid expired token | the R2-M1 allow-list

## Summary
The round-1 fixes are real: the non-stale path no longer writes FAILED without a signed, bound FAILURE, a pending payment blocks the timeout, buyer_id cannot be linked to the user, and the port and isolation fixes landed. Two MAJORs remain. The stale fallback treats "older than 35 min and not a signed SUCCESS" as proof of non-payment, and the daily reconcile is the job that hits it. The new held state has no exit. If the signature formula is wrong, every real payment ends up in that held state.
