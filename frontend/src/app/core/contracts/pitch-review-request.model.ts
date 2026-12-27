export interface PitchReviewRequest {
  transcript: string;
  target_seconds: number;
  feedback_received?: string;
}
