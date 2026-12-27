import { PitchIssue } from '@core/contracts/pitch-issue.model';

export interface PitchReview {
  word_count: number;
  estimated_seconds: number;
  target_seconds: number;
  first_impression: string;
  strengths: string[];
  issues: PitchIssue[];
  missing: string[];
  suggested_script: string;
  likely_questions: string[];
}
