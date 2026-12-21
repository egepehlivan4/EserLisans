# Brutally Honest Review — iyzico sandbox (round 3, final)

**Date:** 2026-12-21
**Target:** `git diff 57e29ae..3987d5e` and `main..3987d5e`
**Type:** code
**Verdict:** REVISE
**Coverage:** checked 24 functions, migration a1c3e5f70006, 6 fixtures, tests, README/EKSIKLER.
**Not checked:**
- (1) retrieve after a declined card followed by a successful one on the same token (no fixture)
- (2) the retrieve response while 3DS is still in progress
- (3) whether iyzico actually refuses the page after 1800 s
- (4) tests were not run

**Open list:**
- R3-M1 `payments_iyzico.py:201-212` — r3
- R3-M2 `scripts/iyzico_odeme_sonuclandir.py:66-99` — r3

## Prior findings
- BHR-M1 — CLOSED; a narrower instance of the same class is raised as R3-M1
- BHR-M3 — CLOSED (signed live fixture plus a live verification test)
- R2-M1 — CLOSED
- R2-M2 — CLOSED
- Codex-r2-MAJOR — CLOSED (owner decision BR-12)
- Codex-OPEN — CLOSED

## Findings

### MAJOR
- **R3-M1 `payments_iyzico.py:201-212, :280-283`** (class: a payment that was captured, or could be captured, is written as FAILED; origin: fix-text)
  - Problem: after expiry, a FAILURE bound to the token is accepted as "no payment" evidence. Suppose the buyer's card is declined and a second card then succeeds on the same page. If retrieve reports the first attempt rather than the last, the money is taken but the payment is written FAILED. This "latest attempt" behaviour has not been measured.
  - Fix: record `callback_received_at` on the callback, and do not accept FAILURE as evidence when it is set (send it to review instead). Add a test, and capture a live fixture (BLOCKED).
- **R3-M2 `scripts/iyzico_odeme_sonuclandir.py:66-99`** (same class; origin: fix-text)
  - Problem: `basarisiz` is accepted even while the page can still be paid, and the script never cross-checks with retrieve.
  - Fix:
    - Refuse unless `is_stale`.
    - Call retrieve, and refuse `basarisiz` on a verified SUCCESS (refund first).
    - Make `--iyzico-odeme-no` required for `basarili`.
    - Add tests.

### MINOR / NIT
- MINOR: after a payment whose callback was lost, "öde" returns 409 "ödeme beklemiyor" → return success inside the loop, and reload the list in the frontend catch.
- MINOR: the "same page" note is wrong after 25 minutes → add a `page_resumable` field.
- MINOR: an expired request with a payment in review shows no message.
- MINOR: the "Ödemeniz alınamadı" email text is wrong for script/PROVIDER_ERROR cases ("incelemedeki", "tekrar deneyin").
- NIT: for 5122 the binding is the token we sent; conversationId is only echoed back. The comment and EKSIKLER should say so.
- NIT: the fixture test checks the `imza_dogru` field; the real verification only runs under `-m iyzico`.

## Blocked
- owner | On a single page, card 4111…1129 is declined, then 5528…0008 succeeds; capture retrieve while the page is open and again after 36 min | decides R3-M1
- owner (optional) | Retrieve while the 3DS bank page is open | not_checked (2)

## Summary
All six prior CRITICAL/MAJOR findings are closed. Two MAJORs of the same "paid but written FAILED" class remain:
- The FAILURE-as-evidence rule rests on an unmeasured "latest attempt" assumption, and this is exactly the owner's retry scenario.
- The operator script can write `basarisiz` for a page that can still be paid, without asking iyzico.

The back-button, review-message and BR-12 requirements are met on the main path.
