import { InterviewKind } from '@core/contracts/interview-kind.model';
import { InterviewOutcome } from '@core/contracts/interview-outcome.model';

export interface InterviewRound {
  id: string;
  application_id: string;
  kind: InterviewKind;
  scheduled_at: string;
  duration_minutes: number;
  location: string | null;
  interviewer: string | null;
  notes: string | null;
  outcome: InterviewOutcome;
}
