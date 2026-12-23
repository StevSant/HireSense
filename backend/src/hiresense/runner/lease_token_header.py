from __future__ import annotations

# HTTP header carrying the per-lease fencing token the server issued with the
# lease (#277). Mirrors `hiresense.submission.api.lease_token_header`; the
# runner keeps its own copy because it imports nothing from the backend's
# modules, and the end-to-end runner tests fail if the two drift apart.
LEASE_TOKEN_HEADER = "X-Lease-Token"
