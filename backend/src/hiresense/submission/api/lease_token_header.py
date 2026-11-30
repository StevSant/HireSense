from __future__ import annotations

# HTTP header carrying the per-lease fencing token on every runner call after
# `/submission/lease` (#277). The runner keeps its own copy of this name in
# `hiresense.runner.lease_token_header`, because it imports nothing from the
# backend's modules; the end-to-end runner tests fail if the two drift apart.
LEASE_TOKEN_HEADER = "X-Lease-Token"
