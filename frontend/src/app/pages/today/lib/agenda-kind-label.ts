import { AgendaItemKind } from '@core/contracts/agenda-item-kind.model';

export const AGENDA_KIND_LABEL: Record<AgendaItemKind, string> = {
  interview_upcoming: 'Interview',
  interview_debrief: 'After interview',
  offer_decision: 'Offer',
  follow_up: 'Follow up',
  apply: 'Apply',
  no_response: 'No response',
  posting_closed: 'Posting closed',
};
