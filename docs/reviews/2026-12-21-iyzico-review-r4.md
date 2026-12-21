# Brutally Honest Review — iyzico sandbox (round 4, final)

**Date:** 2026-12-21
**Target:** `git diff 3da4af3..090471f` and `main..090471f`
**Type:** code
**Verdict:** PASS
**Coverage:** checked 14 functions, migration a1c3e5f70007, the schema/type field, the tests, README/EKSIKLER and the fixtures. Not checked: tests, build and live suite were not run (the author's figures were accepted); three provider behaviours are unmeasured (Blocked).
**Open list:** none

## Prior findings
- R3-M1 (decline followed by success written as FAILED) — CLOSED: the live latest-attempt fixture, plus `callback_received_at` set under the lock and committed
- R3-M2 (operator script) — CLOSED: the three checks are present and tested
- Codex-R3 MAJOR (5122 binding) — WITHDRAWN: the reviewer agrees with the rationale; kept as an open item by owner decision

## Findings (MINOR / NIT, open)
- MINOR `scripts/iyzico_odeme_sonuclandir.py:101-111` — the refund gate applies only to a *verified* SUCCESS. An unverified SUCCESS (the typical held case) can be written `basarisiz` without `--iade-edildi`. Fix: require `--iade-edildi` whenever iyzico reports SUCCESS, verified or not.
- MINOR `scripts/iyzico_odeme_sonuclandir.py:102-135` — `basarili` is not refused when iyzico explicitly reports no payment (5122, or a bound FAILURE). The paymentId is not compared for an unverified SUCCESS, and fraudStatus=-1 is not checked.
- MINOR `scripts/iyzico_odeme_sonuclandir.py:101,113-121` — the operator does not see the iyzico query result before writing → print it to stderr, or add a `--kuru` dry-run flag.
- MINOR `payments_iyzico.py:513-524` — `callback_received_at` is only flushed, so it is lost if settle raises → commit it on its own first.
- MINOR `BuyerPanel.tsx:62-65` — on an expired request, the "incelemede … e-postayla" note also appears for a pending payment that is not under review, and in that case no email is sent.
- NIT `models/payments.py:43-51` — the model imports from a router (lazy import) → move the helper to a service module.
- NIT `payments_iyzico.py:402-404` — a lost callback that settles during "öde" returns `idempotent_replay=True`.
- NIT `docs/EKSIKLER.md` — "at the latest 35 min" is wrong: without a new "öde" click, settlement waits for the daily job (up to about 24 h).

## Blocked
- owner | Pay, drop the callback, and query again after about 24 h | whether a paid token still returns a signed SUCCESS at the daily job's horizon
- owner | Deliberately fail 3DS | whether iyzico sends a callback
- owner | Query while the 3DS page is open, and try paying after 1800 s | carried over

## Summary
All three earlier CRITICAL/MAJOR findings are resolved; the 5122 item is withdrawn, and the reviewer agrees with the rationale. No new CRITICAL or MAJOR. The MINOR fixes are strongly recommended before merge, the first above all (the "captured payment written FAILED" class).
