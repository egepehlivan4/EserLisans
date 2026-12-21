# Codex review — iyzico, single round for commit d16b839

**Date:** 2026-12-21 · `git show d16b839` · `codex exec -s read-only`

- **MAJOR — `backend/app/services/iyzico_client.py:171-179`**  
  The Authorization header contains the API key (base64 encoded, so readily recoverable). It is passed to `httpx`, whose underlying `httpcore` debug logging can include request headers. The new logging test captures this module’s warning but does not exercise `httpcore` debug logs, so it can pass while an API key reaches logs when HTTP transport logging is enabled. Redact `Authorization` in the transport logging path, or ensure request headers are never emitted by the configured HTTP logging; add a regression test that captures `httpcore` debug output for a real `httpx` transport.  
  **Concrete fix:** prevent `httpcore` from logging request headers for this client, or route requests through a transport that redacts them before logging.

VERDICT: REVISE

## Author's measurement (not fixed; owner's decision pending)

- Real `httpx.HTTPTransport` + local HTTP server, root/httpx/httpcore loggers at DEBUG, fake keys: 11 log lines; none contain `Authorization`, `IYZWSv2`, or the API key in plain or base64-prefix form. httpcore logs only `<Request [b'POST']>` plus the *response* headers.
- The finding concerns the API key (not the secret), and the header was built the same way before this commit.
