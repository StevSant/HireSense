import { AgendaItem } from '@core/contracts/agenda-item.model';
import { AgendaPipeline } from '@core/contracts/agenda-pipeline.model';
import { AgendaSetupStep } from '@core/contracts/agenda-setup-step.model';

export interface Agenda {
  generated_at: string;
  items: AgendaItem[];
  pipeline: AgendaPipeline;
  pending_inbox_signals: number;
  setup: AgendaSetupStep[];
}
