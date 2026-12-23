import { AgendaPriority } from '@core/contracts/agenda-priority.model';

export const AGENDA_SECTIONS: readonly { priority: AgendaPriority; label: string }[] = [
  { priority: 'urgent', label: 'Do first' },
  { priority: 'normal', label: 'Next' },
  { priority: 'low', label: 'When you have a minute' },
];
