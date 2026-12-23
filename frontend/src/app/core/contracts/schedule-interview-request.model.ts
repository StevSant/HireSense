import { InterviewKind } from '@core/contracts/interview-kind.model';

export interface ScheduleInterviewRequest {
  application_id: string;
  kind: InterviewKind;
  /** ISO timestamp with an offset; the API rejects naive times. */
  scheduled_at: string;
  duration_minutes: number;
  location?: string;
  interviewer?: string;
  notes?: string;
}
