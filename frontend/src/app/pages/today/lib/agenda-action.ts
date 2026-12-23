import { AgendaItem } from '@core/contracts/agenda-item.model';
import { AgendaAction } from './agenda-action.model';

/** Where an agenda item takes the user to actually get it done. */
export function agendaAction(item: AgendaItem): AgendaAction {
  const application = `/dashboard/applications/${item.application_id}`;
  switch (item.kind) {
    case 'interview_upcoming':
      return { label: 'Prepare', path: application, queryParams: { tab: 'interview' } };
    case 'interview_debrief':
      return { label: 'Record outcome', path: application, queryParams: { tab: 'interview' } };
    case 'apply':
      return { label: 'Prepare application', path: application, queryParams: { tab: 'apply' } };
    case 'follow_up':
    case 'no_response':
      return {
        label: 'Draft message',
        path: '/dashboard/outreach',
        queryParams: { application_id: item.application_id },
      };
    case 'offer_decision':
    case 'posting_closed':
      return { label: 'Open application', path: application, queryParams: {} };
  }
}
