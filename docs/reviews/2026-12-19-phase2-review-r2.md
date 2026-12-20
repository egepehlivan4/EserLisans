# Brutally Honest Review — phase2-v12-uyum (round 2)

**Date:** 2026-12-19
**Target:** `git diff main...HEAD` at 98f5380 (round-1 fixes)
**Type:** code
**Verdict:** REVISE
**Coverage:** checked 31 functions; not_checked: AuthorPanel/BuyerPanel/RegisterPage rendering logic (API calls only), no tests/containers run by reviewer
**Open list:** works.py:855-899 → auth.py:190 → licensing.py:599/664 — r2

## Prior findings
- revenue_service.py:91-101 (C1) — CLOSED
- licensing.py:725 + reports.py:207-222 (M1) — CLOSED
- licensing.py:931-947 (M2) — CLOSED

## Findings

### CRITICAL
- **backend/app/routers/works.py:855-899 (invite_author_to_work)** (class: money allocation breaks after the card is charged — same class as r1 C1; origin: missed-r1; instances: invite endpoint works.py:855, acceptance auth.py:190, approval works.py:725, single caller licensing.py:664 after charge at :599) — inviting an author to a licensable work (UI showed the button on every work, default 50 %) makes splits total 150 % once the invitee registers; the next payment charges the card, then `calculate_revenue_shares` raises, rollback, 500, no Payment row.
  - Fix: invite only on `pending_approval` works and only within the free share; approval requires splits = 100; compute the breakdown before charging; hide the button in PublisherPanel for other statuses.

### MINOR / NIT
- licensing.py:515-519 — `free_license: true` not redacted for admin; free-text comment/reason may carry amounts.
- works.py:705-726 — pending-invite count ignores `expires_at`; no invitation expiry/cancel path.
- NIT AuditLogSection.tsx — old_value not shown; nested values print "[object Object]"; "organization" filter matches nothing.

## Summary
Round-1 blockers are fixed; the class sweep found a worse hole in the same class (split total > 100 via late invite, charge before calculation). Fix before push.
