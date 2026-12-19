# Fix log — round 2 (BHR)

## Applied
- CRITICAL invite/split total: `works.py` invite → 409 unless the work is `pending_approval`; 422 "Yazar payları toplamı %100'ü aşamaz." when linked shares + open (unexpired) invitations + new share > 100. Approval (`decide_on_terms`) opens the work only when linked splits total exactly 100. `licensing.py` pay computes `calculate_revenue_shares` before `adapter.charge`; ValueError → 409 and no charge. `PublisherPanel.tsx` shows "Yazar Davet Et" only for `pending_approval` works. Test: `test_invite_cannot_push_author_shares_over_100_or_touch_licensable_work`.

## Deferred (to docs/EKSIKLER.md 0.6 "Review notları")
- r2 MINOR free_license key (R9), r2 MINOR invitation expiry (R10), r2 NIT audit log display (R11); all r1 MINOR/NIT and Codex MEDIUM/LOW (R1–R8).

## Verification
- SQLite: 393 passed, 6 skipped; PostgreSQL: 399 passed; coverage 92 % (both); `npm run build` OK.
