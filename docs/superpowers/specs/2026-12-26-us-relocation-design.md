# US relocation: routes, pitch practice and founder outreach

## Goal

Help a candidate outside the US find work that leads to moving there, and present
their projects well enough to win it.

## Routes (`international_pathway`)

| Route | Meaning |
|---|---|
| `remote_latam` | Remote role open to Latin America: names the region, lists 3+ of its countries, or names no place |
| `us_visa_sponsorship` | US role whose posting mentions visa sponsorship |
| `us_internship` | US internship (by title) that does not refuse sponsorship. A lead to ask about J-1, not an offer |
| `us_past_sponsor` | US role at an employer with new H-1B approvals on record that does not refuse sponsorship |
| `us_visa_not_required` | US role whose posting says US citizenship or a visa is not required. A lead to ask about relocating, not an offer |
| `us_move` | Any of the four US routes, ranked by chance of moving |

`us_move` ranks by stated sponsorship first, then no visa required, past approvals, internship, salary
target and match. Roles one level above the candidate rank a little lower; two or more drop below reachable
ones. Every rank carries its reasons. US routes ignore the "jobs I can take from my
country" filter, which would otherwise empty them.

Company size is not ranked: too few sources state it.

## H-1B record

`H1B_EMPLOYER_DATA_PATH` points to a file the operator exports from the USCIS H-1B
Employer Data Hub. It is read into memory at startup; there is no table or migration.
Matching is by normalized company name, so a company filing under another legal name
shows as unknown, never as a non-sponsor.

## Pitch practice (`/interview/pitch`)

Reviews a pasted transcript and practice answers. Nothing is stored. Spoken length is
computed, and criticism quoting words that were never said is dropped.

## Founder outreach

`audience=founder` leads with the strongest project instead of the vacancy, may include
a video link, and never raises visas or salary. Drafts only: the user sends them.
