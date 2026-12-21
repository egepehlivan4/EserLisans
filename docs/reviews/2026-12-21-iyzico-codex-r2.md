# Codex review — iyzico sandbox (round 2)

**Date:** 2026-12-21 · **Target:** `git diff 20dae7f..57e29ae` (fixes), `main..57e29ae` · `codex exec -s read-only`

## Round‑1 findings

- **OPEN — Failure results could bypass verification.** `_failure_verified` now requires a signed `status=success`, `paymentStatus=FAILURE` response whose conversation ID and token match the payment ([payments_iyzico.py:140](/Users/ege/Desktop/EserLisans/backend/app/routers/payments_iyzico.py:140)). That closes the original unsigned-failure path. However, the round‑1 test finding was also that the tests could not establish iyzico’s real retrieve signature formula. The fake now writes the formula separately, but there is still no captured, signed live response fixture; the fix log records that check as blocked. A mismatch fails safe by holding the payment pending, but the provider’s actual formula remains unverified.
- **CLOSED — Stable buyer identifier sent to iyzico.** The initialize payload now uses `EL-ODEME-<payment id>` ([payments_iyzico.py:353](/Users/ege/Desktop/EserLisans/backend/app/routers/payments_iyzico.py:353)), so it is payment-scoped rather than derived from the user ID.
- **CLOSED — Redirect host accepted arbitrary ports.** The backend rejects explicit ports ([payments_iyzico.py:81](/Users/ege/Desktop/EserLisans/backend/app/routers/payments_iyzico.py:81)); the frontend does the same ([BuyerPanel.tsx:27](/Users/ege/Desktop/EserLisans/frontend/src/pages/BuyerPanel.tsx:27)). Tests cover a nonstandard port and bad host.

## New review findings

- **MAJOR — A pending payment can block the buyer indefinitely.** After the 35-minute stale threshold, if retrieve is still unavailable, settlement returns pending; the request remains excluded from the 7-day timeout while any payment is pending. New attempts then return 409 because the old payment has no reusable page once stale ([payments_iyzico.py:194](/Users/ege/Desktop/EserLisans/backend/app/routers/payments_iyzico.py:194), [payments_iyzico.py:320](/Users/ege/Desktop/EserLisans/backend/app/routers/payments_iyzico.py:320), [licensing.py:937](/Users/ege/Desktop/EserLisans/backend/app/routers/licensing.py:937)). A prolonged provider outage can therefore leave a buyer unable to pay or reopen the request forever. **Fix:** add an explicit recovery path for stale, unresolved payments: keep the record immutable and block duplicate charges until reconciliation establishes a safe outcome, then provide an admin resolution/refund workflow and a defined buyer-facing state. Do not expire the request solely because retrieve failed.

- **MINOR — Live retrieve signature behavior remains unproven by the tests.** The unit test verifies the production signature helper against a manually assembled expected string ([test_iyzico_odeme.py:58](/Users/ege/Desktop/EserLisans/backend/tests/test_iyzico_odeme.py:58)); the fake provider independently assembles a similar formula ([test_iyzico_odeme.py:208](/Users/ege/Desktop/EserLisans/backend/tests/test_iyzico_odeme.py:208)). Neither proves the field order or formatting used by a real sandbox response. The fail-safe hold reduces the risk of an incorrect signature formula causing a false failure, but it can also leave real paid orders stuck pending. **Fix:** add a captured signed sandbox retrieve fixture and test the production verifier against it; retain mismatch-to-pending behavior.

The tests described in the fix log cover the state transitions, stale timeout exclusion, resume URL, and per-payment reconcile isolation. I inspected the test cases but did not run them. Their coverage does not resolve the live signature-fixture gap or the indefinite recovery case.

VERDICT: REVISE
