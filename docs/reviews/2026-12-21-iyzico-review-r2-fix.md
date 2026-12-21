# Fix log — iyzico sandbox, round 2 (BHR + Codex)

Snapshot before fixes: `57e29ae`.

Root cause: we did not know how iyzico actually behaves, so each round guessed the semantics of "final", and the same MAJOR kept coming back. Per the global rule, the root cause was settled with live sandbox data before patching: the owner made 3 sandbox payments, and their retrieve responses were captured from inside the backend process. Fixtures (masked): `backend/tests/fixtures/iyzico/`.

Live findings (2026-12-21, measured):
- Paid: signed; our retrieve signature formula verifies (`imza_dogru: true`). This closes BHR-M3 / the Codex OPEN item.
- Declined card (10051): **unsigned**. `status=failure`, `paymentStatus=FAILURE`, with paymentId/basketId/conversationId/token. iyzico shows the error on its own page, sends **no** callback, and accepts another card on the same page.
- Page opened and never paid: unsigned, `errorCode 5122` "Gönderilen tokena ait ödeme bilgisi bulunamadı", with conversationId.
- All three replies are HTTP 200.

## Applied
- **R2-M1 (FAILED from a stale, ambiguous result):**
  - `IyzicoClient._post` now calls `raise_for_status`: any non-2xx reply is treated as unreachable.
  - On a stale token, FAILED is written only with positive evidence (`_no_payment_evidence`): `5122`, or `paymentStatus=FAILURE` whose conversationId, basketId and token match. Anything else (3DS, system error) goes to review.
  - Before the token is stale, no decline is final; this matches the live retry behaviour. `_failure_verified` was removed (iyzico does not sign failures).
  - Tests: `test_sayfa_acikken_ret_kesin_degil_*` (5: unpaid, decline, threeds, system_error, http500) and `test_baska_odemeye_ait_ret_kanit_sayilmaz` (3).
- **R2-M2 + Codex-M (held state has no way out):**
  - `payments.review_flagged_at` (new migration a1c3e5f70006) and outcome `inceleme`.
  - A held payment cannot resume its page; initialize returns 409 with `REVIEW_MESSAGE`. The buyer sees the review message, both in the list and on return.
  - Operator path: `scripts/iyzico_odeme_sonuclandir.py` (owner's decision: a script, not an endpoint, BR-10). Reason text is required, it writes the `payment.manual_resolution` audit entry, and it emails the buyer.
  - BR-12 (owner's decision): a payment under review or unresolved no longer stops the 7-day rule. The request expires with a `logger.critical` entry, and the email mentions a refund. The only exception is a page still open (token not expired, not under review); that request is handled the next day.
  - Simulation mode: reconcile still returns 0. The 7-day rule then expires the request and logs critical, so the row cannot stay frozen silently.
  - Tests: `test_dogrulanamayan_basari_*`, `test_gunluk_gorev_incelemedeki_*` (2), `test_gunluk_gorev_sayfa_acikken_*`, `test_betik_*` (6).
- **MINOR, audit spam:** `_hold` writes the audit row and the CRITICAL log once; repeats log WARNING. The test checks for exactly 1 row and 1 CRITICAL.
- **MINOR, stale page on resume:** `PAGE_VALID_FOR = 25 min`, plus `resumable_page` for both replay and resume. Test: `test_sayfa_gecerliligi_dolunca_*`.
- **MINOR, tamper after signing:** `sign_after_tamper` mode. The binding checks are now tested on their own (5 cases).
- **MINOR, isolation test:** 2 payments; the first raises, the second settles.
- **NIT, frontend:** the duplicate `loadRequests` was removed, and a load error is not overwritten.
- **Owner request 2 (back button):**
  - The list shows "Ödeme tamamlanmadı. Kart reddedildiyse … aynı iyzico sayfasına dönüp başka bir kartla deneyebilirsiniz", or the review message.
  - On a bfcache return, `pageshow` closes the "İşleniyor…" window and reloads the list.
- **New email:** "Ödemeniz alınamadı" (a payment under review failed, or the script marked it failed). It is not in Table 35, but it keeps the "e-postayla bildirilecek" promise. Added to the whitelist in `test_eposta_bildirimleri.py` on purpose.

## Deferred
- none

## Measured
- SQLite: 612 passed, 7 skipped.
- PostgreSQL: 619 passed.
- Migration a1c3e5f70006: downgrade/upgrade round-trip; `alembic check` clean.
- `npm run build`: OK.
