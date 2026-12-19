## HIGH

- [backend/app/routers/auth.py](/Users/ege/Desktop/EserLisans/backend/app/routers/auth.py:185): When registration encounters an expired pending invitation, it now skips it without changing its status. The approval flow still counts every pending invitation, including expired ones, and the invite endpoint rejects a second pending invitation for the same email regardless of expiry. If an invite expires before registration, the work can remain pending indefinitely and the publisher cannot resend that invitation. Mark expired invitations `EXPIRED` when discovered, and exclude expired invitations from approval’s pending count and duplicate check.

The UTC normalization in the new invitation share check is consistent with SQLite’s naive timestamps and PostgreSQL’s aware timestamps. I found no other CRITICAL/HIGH issue in the commit or the full `main...HEAD` diff. Review was read-only; I did not run tests.

**Verdict: REVISE**
