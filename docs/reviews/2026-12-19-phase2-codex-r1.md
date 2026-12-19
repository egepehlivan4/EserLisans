## Findings

- **HIGH — [backend/app/routers/licensing.py](/Users/ege/Desktop/EserLisans/backend/app/routers/licensing.py:936)**  
  **Failure:** An admin can call `/api/licenses/expire-overdue?as_of=9999-12-31`. That runs the expiration job with the supplied future date, expires active licenses, commits the changes, and sends expiration emails.  
  **Suggested fix:** Remove the manual endpoint or make it scheduler-only. If it must remain, reject future dates and prevent callers from selecting the job’s effective date.

- **MEDIUM — [backend/app/routers/reports.py](/Users/ege/Desktop/EserLisans/backend/app/routers/reports.py:88)**  
  **Failure:** A licensee who guesses another license ID gets `403` when submitting a usage report, revealing that the license exists. The non-owner check returns `404` for other license endpoints.  
  **Suggested fix:** Return the same `404` used for a nonexistent license.

- **MEDIUM — [backend/app/routers/works.py](/Users/ege/Desktop/EserLisans/backend/app/routers/works.py:658)**  
  **Failure:** An author who guesses a work ID they do not own gets `403` from the terms-decision endpoint, which distinguishes an existing work from a nonexistent one.  
  **Suggested fix:** Return `404` for works the author cannot access, consistent with the detail endpoint’s visibility check.

- **MEDIUM — [backend/alembic/versions/20261219_1500_a1c3e5f70004_daily_job_payment_timeout.py](/Users/ege/Desktop/EserLisans/backend/alembic/versions/20261219_1500_a1c3e5f70004_daily_job_payment_timeout.py:67)**  
  **Failure:** Existing `awaiting_payment` requests receive a `NULL` `contract_accepted_at` when upgraded. The daily job excludes rows with a null acceptance time, so those requests never time out.  
  **Suggested fix:** Backfill the new column for existing awaiting-payment rows using the best available historical timestamp, such as `updated_at`, or explicitly expire/resolve those rows during migration.

- **LOW — [backend/scripts/db_roles.sql](/Users/ege/Desktop/EserLisans/backend/scripts/db_roles.sql:4)**  
  **Failure:** The role creation statement includes a committed default password. If the script succeeds in creating the role but the later password alteration in `apply_db_roles.py` fails, the role can retain that known password.  
  **Suggested fix:** Create the role without a usable password, or supply its password at creation time from the environment in the same transaction.

## Overall verdict: REVISE

I reviewed the branch diff and commit history read-only. `pdftotext` was unavailable in the environment, so I could not independently extract `isterler.pdf`; I used the branch’s `EKSIKLER.md` summary for the stated requirement context.
