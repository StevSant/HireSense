import { ApplicationStatus } from '@core/contracts/application-status.model';

/** The candidate's latest application to the company behind a listed job. */
export interface PriorApplication {
  title: string;
  status: ApplicationStatus;
  applied_at: string | null;
}
