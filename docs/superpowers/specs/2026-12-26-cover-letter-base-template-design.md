# Cover letters personalized from a base letter — design

**Date:** 2026-12-26
**Status:** approved

## Problem

Cover-letter templates can be saved, but nothing reads them: `CoverLetterGenerator` always writes
from scratch, so every letter loses the candidate's own voice. `{company}` and `{title}` in a
template are never filled in either.

## Decisions

1. **Import.** A `.tex` or `.pdf` letter is split into greeting, body and sign-off and returned to
   the form for review. Nothing is saved until the user saves it. No LLM call.
2. **Default per language.** `cover_letter_templates.is_default`; setting it clears the previous
   default of the same language in the same transaction.
3. **Personalize.** With a base letter, the prompt keeps the voice and most paragraphs, rewrites the
   opening for the company and adds one paragraph linking real experience to the job. Facts come
   only from the letter and the CV. Without one, the existing prompt is unchanged.
4. **Choosing.** The request takes `template_id` and `use_template`. Order: explicit template, then
   the default for the CV language, then none. Autopilot sends neither, so it uses the default.
5. **No doubled greeting.** The PDF adds its own greeting and sign-off, so both are removed from the
   base letter and from the model's output.

## Approaches considered

- **Fill placeholders only:** cheap and predictable, but a letter that never names a company or
  project still reads as generic.
- **Base letter as a style example:** the most tailored, but loses the candidate's wording.
- **Light personalization (chosen):** keeps the wording and adds what is specific to the job.

## Non-goals

Localized PDF greeting and date (the PDF is English-only today), `.docx` import, and showing which
template produced a stored letter.
