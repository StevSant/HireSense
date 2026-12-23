# Daily job-search workflow — design

**Date:** 2026-12-23
**Status:** implemented

## Problem

HireSense is strong up to the moment of applying (ingestion, ranking, tailored documents) and
weak afterwards. Reviewing the app next to comparable open-source tools showed the same gap from
several angles:

| Gap in HireSense | How others handle it |
| --- | --- |
| The app opens on a job table; nothing says what to do *today* | JobSync: dashboard with daily goals and tasks |
| No interview dates anywhere — "Interview" is only a prep generator | JobSync: interview rounds with interviewers and outcomes |
| Follow-ups exist only for outreach messages, not for applications | career-ops: follow-up cadence calculator |
| Silent applications stay "applied" forever and skew the funnel | career-ops: overdue applications are flagged |
| Adding a job found elsewhere means copying every field by hand | JobSync extension, career-ops "paste a URL" |
| Keyword gaps are only visible after an LLM match | Resume-Matcher: local, no-AI keyword report |
| Docker users must run migrations by hand after every start/upgrade | job-ops: `docker compose up`, then onboarding |

Sources: [career-ops](https://github.com/santifer/career-ops),
[JobSync](https://github.com/Gsync/jobsync), [job-ops](https://github.com/DaKheera47/job-ops),
[Resume-Matcher](https://github.com/srbhr/Resume-Matcher). Ideas only; no code was copied.

## Decisions

### 1. `agenda` bounded context

New module owning *scheduled things*: interview rounds, snoozes, and the computed agenda. The agenda
itself is **never stored** — it is derived on every read from tracking, status history, outreach,
rounds and inbox signals, so it cannot drift from the pipeline.

| Item | Raised when | Priority |
| --- | --- | --- |
| `interview_upcoming` | pending round within the horizon | urgent inside 48 h, else normal |
| `interview_debrief` | pending round has ended | urgent |
| `offer_decision` | status is `offered` | urgent |
| `follow_up` | applied/interviewing and quiet for `AGENDA_FOLLOWUP_DAYS` | normal |
| `no_response` | quiet for `AGENDA_NO_RESPONSE_DAYS` | low |
| `apply` | saved for `AGENDA_APPLY_AFTER_DAYS` | normal |
| `posting_closed` | saved, but the posting has closed | low |

- After one follow-up the cadence doubles, so an employer is never nudged weekly.
- "Quiet" counts from the latest of: status change, applied date, outreach event, past interview.
  For `no_response` a message *we* sent does not reset the clock; a reply does.
- Snooze is per (application, item kind).
- Scheduling a round moves a saved/applied application to `interviewing`; closed applications refuse.
- `no_response` only *suggests* closing. Rejected is terminal, so that stays a confirmed human action.

### 2. Calendar export is a download, not a feed

A subscribable feed needs an unauthenticated secret URL. An `.ics` download works with every calendar
and adds no new credential.

### 3. Add by link

`POST /applications/import-url` fetches a public posting and returns a **draft** the user reviews; it
never creates anything. It prefers schema.org `JobPosting` JSON-LD (published for Google Jobs by most
ATSs) and falls back to page metadata. It reuses the ingestion SSRF guard on every redirect hop and
caps the body. It also reports an already-tracked application with the same link.

### 4. Keyword report

`GET /applications/{id}/keyword-report` is deterministic and free. It separates *missing from the
tailored CV but present in your base CV* (safe to add back) from *not in your CV at all* (a real gap —
the UI says not to claim it). It is labelled "keyword coverage", not "ATS score": no ATS publishes a
score, and pretending otherwise would mislead.

### 5. Migrations run on container start

Safe because the app is documented to run as exactly one worker.

## Not in scope

Browser extension (the bookmarklet covers the main case), in-app chat, contacts CRM.
