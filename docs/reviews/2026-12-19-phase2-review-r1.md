# Brutally Honest Review — phase2-v12-uyum (round 1)

**Date:** 2026-12-19
**Target:** `git diff main...HEAD` (branch phase2-v12-uyum, 59 files)
**Type:** code
**Context read:** docs/isterler.pdf (text extract), docs/EKSIKLER.md section 0 (HEAD b05306a)
**Verdict:** REVISE
**Coverage:** checked 34 functions/requirements; not_checked: panel UI behaviour (skimmed for API calls only), types/index.ts, turkce.py, schemas/reports.py, test bodies line by line; no tests or containers run by the reviewer
**Open list:** revenue_service.py:91-101 — r1; licensing.py:725 + reports.py:207-222 — r1; licensing.py:931-947 — r1

## Findings

### CRITICAL
- **backend/app/services/revenue_service.py:91-101** (class: money allocation can go negative and break a DB CHECK after the card is charged; instances: only this one) — the whole rounding excess was taken off the last author with no floor. 0,06 TL, 100 % author share, splits 50/10/10/10/10/10 gave −0,02 for the last author, so `ck_revenue_shares_amount_nonnegative` fails after `adapter.charge()`.
  - Fix: take the excess one kuruş at a time from the currently largest share, never below 0; add a test and an invariant check.

### MAJOR
- **backend/app/routers/licensing.py:725, reports.py:207-222** (class: commercial value not redacted for the admin, FR-4.10.5 / BR-10; instances: only `platform_commission`) — the admin can derive the fee from the commission.
  - Fix: add `platform_commission` to the redaction, or redact by key pattern (`amount|fee|pct|percent|commission`); test every money value in `payment.succeeded`.
- **backend/app/routers/licensing.py:931-947** (class: admin can change license state via a caller-chosen date, BR-10; instances: only this one) — `POST /api/licenses/expire-overdue?as_of=2099-01-01` irreversibly expires every active license and e-mails every licensee.
  - Fix: delete the endpoint (the scheduler covers it); tests call `process_license_expirations` directly.

### MINOR / NIT
- licensing.py:588 — payment is not refused past the 7-day window before the nightly job runs (BR-12).
- works.py:658-662, works.py:795-799, reports.py:88-92, licensing.py:224-228 — 403/409 instead of 404 for records the user cannot see (Tablo 37).
- reports.py:386-405 — CSV formula injection (cells starting with `=`, `+`, `-`, `@`).
- docker-compose.yml:12 — `MIGRATION_DATABASE_URL` (owner password) reaches the backend and scheduler containers.
- core/security.py:72-102 — rate-limiter dictionaries grow without bound under random-email spraying.
- frontend/nginx.conf:38 — `/docs`, `/redoc`, `/openapi.json` are exposed publicly.
- NIT frontend/nginx.conf:49-56 — `/assets/` drops the `Referrer-Policy` header.

## Summary

Three defects block the push: a negative author share on tiny multi-author fees (Kritik), the unredacted `platform_commission` in the audit log, and the admin's mass-expiry endpoint (both Yüksek). The rest are MINOR and go to the "review notları" in EKSIKLER.md.
