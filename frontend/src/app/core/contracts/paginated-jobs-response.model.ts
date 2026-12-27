import { NormalizedJob } from '@core/contracts/normalized-job.model';
import { PriorApplication } from '@core/contracts/prior-application.model';

export interface PaginatedJobsResponse {
  jobs: NormalizedJob[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  connections_by_job?: Record<string, number>;
  prior_applications_by_job?: Record<string, PriorApplication>;
}
