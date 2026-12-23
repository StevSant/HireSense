import { AgendaItemKind } from '@core/contracts/agenda-item-kind.model';
import { AgendaPriority } from '@core/contracts/agenda-priority.model';

/** One thing to do today about one application. */
export interface AgendaItem {
  kind: AgendaItemKind;
  priority: AgendaPriority;
  application_id: string;
  title: string;
  company: string;
  reason: string;
  since: string;
  url: string | null;
  interview_id: string | null;
}
