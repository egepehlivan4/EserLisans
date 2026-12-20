## R3 HIGH: CLOSED

Expired pending invitations are marked `EXPIRED` before the invite duplicate check and before approval counts pending invitations. A publisher can resend to the same email after expiry, and an expired invite no longer blocks approval.

## Review of `b86c11c`

- **Transaction rollback:** `get_db` rolls back when a route raises `HTTPException`. So if an invite attempt marks an expired invitation and then fails the share validation, that expiry update is rolled back. This does not leave an expired token usable: registration checks `expires_at` and rejects it. A later valid invite attempt will mark it expired and commit the replacement invite. The approval path has no `HTTPException` after expiry marking and commits the status change with the approval.
- **Timezone handling:** `_aware()` treats SQLite’s naive timestamps as UTC and preserves timezone-aware values, matching the auth registration helper. The comparisons are sound for both storage forms. At the exact expiry instant, the helper uses `<=` while registration uses `<`; that is a negligible boundary inconsistency, not a CRITICAL or HIGH issue.
- **Registration interaction:** Registration skips other expired pending invites and accepts only unexpired ones. This remains compatible with marking stale invites `EXPIRED` in the work routes.

## Remaining CRITICAL/HIGH

No remaining CRITICAL or HIGH findings found in the `main...HEAD` sweep. I did not repeat the existing MEDIUM/LOW items. Review was read-only; I did not run tests.

**PASS (no CRITICAL/HIGH open)**
