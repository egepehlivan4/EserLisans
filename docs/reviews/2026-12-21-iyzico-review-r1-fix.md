# Fix log — iyzico sandbox, round 1 (BHR + Codex)

Snapshot before fixes: `20dae7f`. Shared root cause of BHR MAJOR 1-3 and Codex MAJOR 1: "final" was decided too eagerly, and FAILED is irreversible under `payments_guard`.

## Applied
- **BHR MAJOR 1 / class "captured money written as FAILED"**, all 5 instances: `settle_pending_payment` no longer takes `final`.
  - FAILED is written only for (a) a signed result: `status=success`, `paymentStatus=FAILURE`, signature, `conversationId` and token match (`_failure_verified`); (b) a token that has expired and was not paid (`is_stale`); (c) `fraudStatus=-1`.
  - (2) A verification mismatch on a successful result, and (4) a paid request that can no longer accept payment, call `_hold`: the payment stays pending, with a `payment.verification_failed` audit entry and a CRITICAL log.
  - (3) `fraudStatus` 0/other → pending.
  - (1) Unpaid / 3DS in progress / unsigned error → pending until the token expires.
  - (5) `process_license_expirations`: a request with a pending payment is not expired.
  - Tests: `test_dogrulanamayan_basari_*` (6), `test_fraud_durumu` (3), `test_kesin_olmayan_sonuc_*` (3), `test_odeme_alindi_ama_*`, `test_gunluk_gorev_bekleyen_odemesi_olan_talebi_*`.
- **BHR MAJOR 2 + Codex MAJOR 1** (failure result unsigned): `_failure_verified`. A failure without a signature, or one that does not match, is not final. Test: `test_dogrulanamayan_ret_failed_yazmaz` (3).
- **BHR MAJOR 3** (the test signs with the production helper): FakeIyzico now builds the signature text without the production code (field order written out by hand, prices via `Decimal.normalize`). The real-formula risk is now fail-safe: a mismatch leaves the payment pending; it cannot corrupt the record. The live fixture is BLOCKED (below).
- **Codex MAJOR 2** (`EL-U<user id>` can be linked to the user): `buyer_id = EL-ODEME-<payment id>`. README and EKSIKLER updated.
- **Codex MINOR** (port): `_is_iyzico_page` and the frontend `isIyzicoPaymentPage` reject any port other than the default. Test: `bad_port`, `bad_host`.
- **BHR MINOR** reconcile error isolation: each payment is handled in try/except + rollback; the `licensing.py` docstring is corrected; the mode check now runs before the query. Test: `test_gunluk_gorev_bir_odemenin_hatasi_*`.
- **BHR MINOR** resume: `payments.provider_page_url` (in the same unpushed migration). On a new "öde" while a payment is pending, the same page is returned. Test: `test_initialize_ayni_anahtar_ve_yeni_deneme_ayni_sayfaya_doner`, `test_bekleyen_sonucu_dogrulanamiyorsa_yeni_deneme_409`.
- **BHR MINOR** frontend message: the URL only names the request; the message is built from the request's real status after reloading (active / awaiting_payment + failed / awaiting_payment / other status / no request).
- **BHR MINOR** simulation-mode test: now creates a real pending payment, checks that `make_client` is not called, and that the payment stays pending.
- **BHR MINOR** PENDING check after re-locking, and a non-dict JSON body → `IyzicoUnavailable`. Test: `test_istemci_nesne_olmayan_json_*`.
- **BHR NIT** `/pay`: the iyzico 409 moved below the idempotency replay.
- **BHR NIT** reconcile: mode check before the query (with the isolation change above).

## Deferred
- none

## Blocked (needs the owner)
- One end-to-end sandbox payment with card 5528790000000008. Store the raw retrieve response (signed) as a fixture.
- Check whether the retrieve response for a declined card is signed, and whether the token can still be used after the callback.

## Measured
- SQLite: 595 passed, 7 skipped.
- PostgreSQL: 602 passed.
- Migration: downgrade/upgrade round-trip; `alembic check` reports no new operations.
- `npm run build`: OK.
