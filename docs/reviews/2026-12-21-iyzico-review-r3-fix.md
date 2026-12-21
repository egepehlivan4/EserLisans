# Fix log — iyzico sandbox, round 3 (BHR + Codex)

Snapshot before fixes: `3da4af3`.

Live data (owner test, 2026-12-21): on a single page, card 4111…1129 was declined and 5528…0008 then paid. Retrieve returns the **latest attempt**: a signed SUCCESS that verifies, paymentId 39473094. Fixture: `backend/tests/fixtures/iyzico/retrieve_reddedildi_sonra_odendi.json`. The assumption behind BHR R3-M1 holds in practice; the guard was added anyway, at the owner's request.

## Applied
- **R3-M1** (decline then success): new column `payments.callback_received_at` (migration a1c3e5f70007).
  - `iyzico_callback` sets it under the lock.
  - `_no_payment_evidence` returns False whenever a callback has arrived, so such a payment goes to review.
  - Test: `test_geri_donus_geldiyse_ret_odeme_yok_kaniti_sayilmaz`.
  - Fixture test: decline-then-success is a SUCCESS and is not "no payment" evidence.
- **R3-M2** (operator script):
  - (a) Refuses unless `is_stale`.
  - (b) Asks iyzico via retrieve. On a verified SUCCESS, `basarisiz` is written only with `--iade-edildi`. If iyzico is unreachable, the script stops. The query summary goes into the audit entry.
  - (c) `--iyzico-odeme-no` is required for `basarili`, and on a verified SUCCESS it must match iyzico's paymentId.
  - Tests: `test_betik_sayfa_hala_odenebilirken_*`, `test_betik_iyzico_basarili_derken_*`, `test_betik_iyzicoya_ulasilamazsa_durur`, plus the missing-paymentId case.
- **MINOR, lost-callback payment then "öde":** inside the loop, a `basarili` outcome returns the result (200, succeeded, with the license). The frontend shows success, and `handlePay` reloads the list on error.
- **MINOR, same-page note:** `PaymentResponse.page_resumable`. The note appears only when it is true; otherwise it says "Önceki ödeme denemenizin sonucu birkaç dakika içinde kesinleşecek".
- **MINOR, expired request with a payment in review:** the note now shows for any status; for an expired request it reads "Ödemeniz incelemede; kartınızdan tutar çekildiyse iade edilecek ve e-postayla bildirilecek."
- **MINOR, email text:**
  - "incelemedeki" only when the payment was under review.
  - For a script/PROVIDER_ERROR failure, "Ödeme işlemi tamamlanamadı."
  - "Yeniden ödeme" is suggested only while the request is awaiting payment; otherwise "yeni talep".
- **NIT, 5122 binding wording:** fixed in the `_no_payment_evidence` docstring, README and EKSIKLER.
- **NIT, fixture test name:** renamed; its docstring says the signature is verified only in the live test.
- **Test isolation:** two tests that settled through a callback (iyzico sends no callback for a decline or an unpaid page) now go through the daily-job path. Otherwise the new guard alone would have made them pass, and the binding checks would not be tested on their own.

## Declined (owner decision)
- **Codex R3 MAJOR** (5122 has no token/basket binding): left unchanged at the owner's instruction, and recorded as an open item in the PR description. Rationale:
  - 5122 is iyzico's answer to our own authenticated, TLS retrieve request for the token we stored; the response carries no token, and the conversationId is only an echo.
  - Live data shows a paid token never returns 5122: it is still a signed SUCCESS after expiry, and after decline-then-success.
  - Forging it would need TLS/MITM.
  - The callback guard (R3-M1) also stops 5122 from counting as evidence once a callback has arrived.
