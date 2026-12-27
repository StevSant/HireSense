# Cover Letter Base Template Implementation Plan

**Goal:** Personalize the candidate's own cover letter for each job.
**Spec:** `docs/superpowers/specs/2026-12-26-cover-letter-base-template-design.md`

- [x] **Letter splitting:** `shared/kernel/split_letter.py`: `split_letter(text) -> LetterParts(opening, body, signature)`
- [x] **Import:** `LetterImporter.parse(bytes, extension) -> LetterParts`; `POST /cover-letter-templates/import`
- [x] **Default:** `is_default` column (migration 054); `get_default(language)` on service and repository
- [x] **Generator:** `generate(..., base_letter: str | None)`; output passes through `split_letter`
- [x] **ApplyService:** `generate_cover_letter(..., template_id, use_template)`; unknown template is a 404
- [x] **Frontend:** import button, default checkbox and badge, template picker in the Apply tab

## Review focus

- A letter with no greeting or sign-off keeps its whole text as the body.
- Braces in a letter do not break prompt formatting.
- An unreadable or empty file returns a 400, not a 500.
- Deleting the default falls back to writing from scratch.
- A template list that fails to load does not block generation.
