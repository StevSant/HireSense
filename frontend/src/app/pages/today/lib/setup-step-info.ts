import { AgendaSetupStep } from '@core/contracts/agenda-setup-step.model';
import { PROFILE_ROUTES } from '@core/nav/profile-routes.const';

export const SETUP_STEP_INFO: Record<
  AgendaSetupStep['key'],
  { label: string; hint: string; path: string }
> = {
  profile: {
    label: 'Upload your CV',
    hint: 'Matching, tailored CVs and interview prep all start from it.',
    path: PROFILE_ROUTES.cv,
  },
  jobs: {
    label: 'Fetch jobs',
    hint: 'Pull openings from the job boards and rank them against your profile.',
    path: '/dashboard/ingestion',
  },
  application: {
    label: 'Track your first application',
    hint: 'Save a job you like, or add one from anywhere by pasting its link.',
    path: '/dashboard/applications',
  },
};
