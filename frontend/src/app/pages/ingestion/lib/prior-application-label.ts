import { formatDate } from '@angular/common';
import { PriorApplication } from '@core/contracts/prior-application.model';

/** "Applied Aug 23, 2026 · rejected": the date and, past "applied", the outcome. */
export function priorApplicationLabel(prior: PriorApplication): string {
  const sent = prior.applied_at
    ? ` ${formatDate(prior.applied_at, 'mediumDate', 'en-US')}`
    : ' before';
  const outcome = prior.status === 'applied' ? '' : ` · ${prior.status}`;
  return `Applied${sent}${outcome}`;
}
