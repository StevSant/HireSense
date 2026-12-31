from __future__ import annotations

# Part of every LLM score's cache fingerprint. Change it when ``posting_excerpt``
# changes what the model reads, so scores computed from the old text are not reused.
EXCERPT_VERSION = "requirements-excerpt-1"
