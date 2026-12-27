from __future__ import annotations

import html
import re

# Postings are untrusted: no pattern may have two adjacent runs that match the
# same characters, or a long run of spaces takes quadratic time.
_BLOCK_TAG = re.compile(r"</?(?:p|br|div|li|ul|ol|h[1-6]|tr|section)\b[^<>]*>", re.I)
_TAG = re.compile(r"</?[a-z][^<>]*>", re.I)
_SPACES = re.compile(r"[^\S\n]+")
_BLANK_LINES = re.compile(r" ?\n[ \n]*")


def plain_posting_text(description: str) -> str:
    """Posting text without markup, one block per line.

    Company portals are stored as HTML (some of it escaped twice), and tags used
    up most of the scorers' character budgets. This is a regex pass rather than
    ``strip_html`` because it runs over the whole corpus, not one job at a time.
    """
    if not description:
        return ""
    text = html.unescape(description)
    if "<" in text:
        text = _TAG.sub("", _BLOCK_TAG.sub("\n", text))
    text = _SPACES.sub(" ", html.unescape(text))
    return _BLANK_LINES.sub("\n", text).strip()
