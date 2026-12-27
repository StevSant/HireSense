# Matching quality

## Why

The job list has two stages: a rough score ranks every job, and an LLM scores the best of them.
The rough score was close to random, so good jobs never reached the LLM. The LLM then read
mostly company introductions and HTML tags instead of requirements.

## Findings (local corpus, 10,680 open jobs)

- Almost no source sends structured skills. The fallback gave 25% per candidate skill mentioned,
  so four mentions anywhere in a posting scored 100%.
- Career level was not part of the rough score.
- A job without a similarity score was ranked on skills alone, which beat jobs with both signals.
- Portal descriptions are HTML. The LLM saw their first 1,500 characters and 2,500 of the CV.
- The profile hash covered 4,000 characters, so later CV edits kept stale scores.

## Approaches

1. **Better cheap signals, same two stages (chosen).** No new infrastructure or migration.
2. Send every job to the LLM. Accurate, but cost grows with the corpus on every CV edit.
3. New embeddings from cleaned text. Measured: no gain, and it re-embeds the whole corpus.

## Design

- `job_signals/`: reads the technologies and level a posting asks for, cached until its text
  changes. The skill score is the share of what is asked for that the candidate has. Title
  technologies count more and ubiquitous ones less.
- `posting_text/`: plain text, and an excerpt that keeps the role and requirements.
- The rough score loses `PRERANK_LEVEL_PENALTY` per level above the candidate.
- Jobs without a vector are given the lowest similarity returned.
- A posting naming no technology scores 0 on skills (1 of 56 was a good job), or stays unscored
  when it has no similarity either.
- Jobs without an LLM score may sit `INGESTION_ROUGH_SCORE_MARGIN` below the default minimum.
  This only applies when an LLM is configured. A `min_score` sent by the client is applied as given.
- The scorers get one CV instead of every translation.
- The digest floor moves from 0.6 to 0.45 because scores are no longer inflated.

## Measured result

300 jobs (150 random) labelled by the quick-scoring model from the full posting and CV.
"Pairs" is how often a good job (>= 0.5) outranks another one; 50% is random.

| Rough ranking | Pairs, all | Pairs, random jobs | Strong fits in top 30 |
|---|---|---|---|
| Before | 62% | 53% | 0 |
| After | 84% | 87% | 8 |

On 120 of those jobs the shorter production prompt agrees with the full-text verdict 85% of the
time, up from 76%, and misses 14 of 50 good jobs, down from 23.

## Limits

- The labels come from a model, not from the candidate, and from one profile.
- The random sample holds 11 good jobs, so its figures are approximate.
- The vocabulary covers software. Other professions keep the previous mention count.
- Existing LLM scores are recomputed once, and each costs about 50% more than before.
