# Codex review — iyzico sandbox (round 3, final)

**Date:** 2026-12-21 · **Target:** `git diff 57e29ae..3987d5e`, `main..3987d5e` · `codex exec -s read-only`

## Round‑2 findings

- **Live retrieve signature — CLOSED.** The fix log reports that the captured paid sandbox responses verify, and the fixtures retain signed paid responses. The test at [test_iyzico_odeme.py:948](/Users/ege/Desktop/EserLisans/backend/tests/test_iyzico_odeme.py:948) verifies those fixtures with the configured secret. That addresses the round‑2 signature evidence gap.
- **Stale unresolved payment can block the buyer indefinitely — CLOSED, with an operational dependency.** Held or stale unresolved payments no longer exclude a request from the 7‑day expiration query; the job logs a critical instruction to inspect and resolve pending payments. The operator script provides a manual resolution path. Until an operator acts, the buyer can remain unable to retry; after expiration, the buyer cannot pay against that request. This is now a defined escalation and expiry path rather than indefinite pending status.

## Final review findings

- **MAJOR — `5122` failure evidence is not bound to the stored token or basket.** [payments_iyzico.py:201](/Users/ege/Desktop/EserLisans/backend/app/routers/payments_iyzico.py:201) accepts any `status=failure` response with the payment’s `conversationId` and a `5122` code. The live 5122 fixtures contain only `conversationId` and the error code, so they do not establish token or basket binding. This permits an unsigned response without those bindings to mark the payment failed, despite the rule that FAILED must only be written with positive, payment-specific evidence. **Fix:** require the response token and basket ID to match when present; for 5122, establish and test a provider-supported binding that ties the response to the submitted token. If the response cannot prove that binding, hold for review instead of writing FAILED.

- **MINOR — Buyer can remain blocked while review is unresolved.** [payments_iyzico.py:388](/Users/ege/Desktop/EserLisans/backend/app/routers/payments_iyzico.py:388) returns 409 for a held payment, while [BuyerPanel.tsx:687](/Users/ege/Desktop/EserLisans/frontend/src/pages/BuyerPanel.tsx:687) removes the payment action and displays the review message. The script is a real resolution path, but it requires an operator to act; the 7‑day rule eventually expires the request and instructs operators to refund if charged. **Fix:** keep the review state and no-duplicate-payment behavior, but define an operator response target and give buyers a clear follow-up route if review remains unresolved. The stated 7‑day expiry/refund path should be reflected in the buyer-facing message.

The fix diff addresses the review flag lifecycle, FAILED write points, expiry logging, operator script transaction and audit, and frontend return handling. Tests exercise several important state transitions and recorded live fixtures. They do **not** prove a token/basket binding for the 5122 case; the captured 5122 responses omit those fields. I did not run tests.

VERDICT: REVISE
