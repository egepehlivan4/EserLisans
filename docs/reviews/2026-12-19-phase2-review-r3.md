# Brutally Honest Review — phase2-v12-uyum (round 3)

**Date:** 2026-12-19
**Target:** `git diff main...HEAD` at 3d793ac (round-2 fix). Commit b86c11c (Codex r3 fix) landed after this round and is not covered by it.
**Type:** code
**Verdict:** PASS
**Coverage:** checked 14 functions (invite, approval, create_work, pay, invitation acceptance, audit redaction, admin router; AuthorPanel, BuyerPanel, RegisterPage); not_checked: test counts and containers (reviewer is read-only)
**Open list:** none

## Prior findings
- works.py invite → auth.py:190 → licensing.py pay (r2 C2) — CLOSED

## Findings

### MINOR / NIT
- MINOR docs/EKSIKLER.md 0.5 — promised an r3 result that was not there; Codex r3 not mentioned (fixed in the docs update after Codex r4).
- MINOR PublisherPanel.tsx — "Yazar Davet Et" shows on every pending work with default 50 %, but new works already allocate 100 %, so the invite almost always gets 422. Suggest returning the free share and showing the button only when it is > 0.
- MINOR licensing.py:602-616 — no regression test proves the card is not charged when splits are invalid.
- MINOR works.py invite — no check whether the e-mail already belongs to a registered account (FR-4.2.8/4.2.9 are enforced only in create_work); such an invitation can never be accepted and blocks approval until it expires (14 days).
- NIT works.py vs auth.py — expiry boundary defined twice (`> now` vs `< now`); `_aware` duplicates `auth._as_utc`.
- NIT AuthorPanel.tsx:387, :446-447 — proposed share/fee not reset when switching the revision form to another work.

## Summary
The r2 Critical is closed: invite gated on status and free share, licensable only at splits = 100, breakdown before charge. No CRITICAL/MAJOR. Remaining items are minor and go to the review notes.
