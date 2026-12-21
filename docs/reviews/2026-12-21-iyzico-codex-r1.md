# Codex review — iyzico sandbox (round 1)

**Date:** 2026-12-21 · **Target:** `git diff main..20dae7f` · `codex exec -s read-only`

- **MAJOR — Failed payment results bypass signature verification** — [payments_iyzico.py](/Users/ege/Desktop/EserLisans/backend/app/routers/payments_iyzico.py:158). Retrieve responses are signature-checked only when they say `paymentStatus == "SUCCESS"`. Other responses can set a payment to failed based on `errorCode` without verifying their signature or matching their token, conversation, basket, currency, and amount. Verify the signature and bind the response to the payment before recording *any* result; reject unverifiable responses and leave the payment pending for reconciliation.

- **MAJOR — A stable user identifier is sent to iyzico** — [payments_iyzico.py](/Users/ege/Desktop/EserLisans/backend/app/routers/payments_iyzico.py:319). `buyer_id` is `EL-U<user id>`, which is a persistent, linkable identifier and conflicts with the requirement to send no personal data to iyzico. Use a non-user-derived opaque identifier, such as one generated per payment, and ensure it cannot be used to identify or link a buyer.

- **MINOR — Redirect host check accepts arbitrary ports** — [payments_iyzico.py](/Users/ege/Desktop/EserLisans/backend/app/routers/payments_iyzico.py:337). The backend accepts any HTTPS URL whose hostname ends in `.iyzipay.com`, including a nonstandard port. Since the frontend applies the same check, both layers should require an allowed iyzipay hostname **and** the default HTTPS port (or no explicit port).

VERDICT: REVISE
