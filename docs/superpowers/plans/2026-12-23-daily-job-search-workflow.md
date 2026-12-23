# Daily job-search workflow — plan

Spec: [`2026-12-23-daily-job-search-workflow-design.md`](../specs/2026-12-23-daily-job-search-workflow-design.md)

1. `agenda` backend: domain, ports, ORM + migration 053, repositories, routes, composition, config.
2. Scheduler job `agenda_digest` + notification email.
3. `applications`: link import (extractor, SSRF-safe fetcher, route) and keyword report.
4. Frontend: Today page (new landing route), interview schedule in the application's Interview tab,
   link import in the create dialog, keyword report in the CV tab, stale-posting chip.
5. Compose runs migrations on start; README and demo fixtures updated.
6. Verify: all CI gates, migration on live Postgres, and a browser walk-through of the real app.
