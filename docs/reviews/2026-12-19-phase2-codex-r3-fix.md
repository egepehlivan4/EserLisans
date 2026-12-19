# Fix log — Codex round 3

## Applied
- HIGH auth.py:185 / works.py approval + invite: expired pending invitations stayed `pending`, blocked approval forever and blocked re-inviting the same e-mail. New `_expire_stale_invitations` (works.py) marks them `expired` before the invite checks and before the approval count. Test: `test_expired_invitation_can_be_resent_and_does_not_block_forever`.

## Verification
- SQLite: 394 passed, 6 skipped; PostgreSQL: 400 passed.
