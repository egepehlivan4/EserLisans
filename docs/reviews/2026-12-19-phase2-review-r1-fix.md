# Fix log — round 1 (BHR + Codex)

## Applied
- BHR CRITICAL revenue_service.py:91-101 — the excess is now taken one kuruş at a time from the currently largest share (ties: the later author); a ValueError guards negatives. Tests: `test_rounding_excess_never_makes_an_author_share_negative` (the reviewer's 0,06 TL / 6-author reproducer) and `test_revenue_split_invariants` (275 cases: no negative share, total = fee).
- BHR MAJOR audit redaction — `reports.py` redacts by key pattern `amount|fee|pct|percent|commission|share` in addition to the key list; the test asserts every money value of `payment.succeeded` is `[gizli]` for the admin.
- BHR MAJOR + Codex HIGH expire endpoint — `/api/licenses/expire-overdue`, `ExpireLicensesResponse` (backend and TS) removed; tests call `process_license_expirations` directly and assert the endpoint is gone.

## Adjusted
- Tie-break: the reviewer's sketch favoured the first author on ties; it was changed to the later author so the hand-computed B7 scenario (0,04 TL, 50/50) keeps its documented result.

## Deferred (MINOR/LOW/MEDIUM — per the user's rule they are recorded as known review notes)
- BHR MINOR ×7 + NIT ×1, Codex MEDIUM ×3 (403 leaks in works.py and reports.py; NULL `contract_accepted_at` for pre-existing awaiting_payment rows) and Codex LOW ×1 (default password in db_roles.sql).
