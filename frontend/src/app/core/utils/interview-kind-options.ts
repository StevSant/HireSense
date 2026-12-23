import { InterviewKind } from '@core/contracts/interview-kind.model';

/** Every interview round kind with the words the user sees, in process order. */
export const INTERVIEW_KIND_OPTIONS: readonly { value: InterviewKind; label: string }[] = [
  { value: 'recruiter_screen', label: 'Recruiter screen' },
  { value: 'hiring_manager', label: 'Hiring manager' },
  { value: 'technical', label: 'Technical' },
  { value: 'take_home', label: 'Take-home' },
  { value: 'system_design', label: 'System design' },
  { value: 'behavioral', label: 'Behavioral' },
  { value: 'final', label: 'Final round' },
  { value: 'other', label: 'Other' },
];
