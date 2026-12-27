import { Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { PitchAnswerFeedback } from '@core/contracts/pitch-answer-feedback.model';
import { PitchReview } from '@core/contracts/pitch-review.model';
import { InterviewService } from '../../core/services/interview.service';
import { LlmRunnerService } from '../../core/services/llm-runner.service';
import { mapLlmError } from '../../core/services/llm-error.util';

const REVIEW_KEY = 'pitch:review';
/** Matches the API's minimum: anything shorter is too little to judge. */
const MIN_TRANSCRIPT_CHARS = 50;

/** Practise explaining a project: review a video transcript, then the questions it invites. */
@Component({
  selector: 'app-pitch',
  standalone: true,
  imports: [FormsModule],
  templateUrl: './pitch.component.html',
  styleUrl: './pitch.component.scss',
})
export class PitchComponent {
  private interview = inject(InterviewService);
  // Root-scoped, so a review survives leaving the page while it runs.
  private runner = inject(LlmRunnerService);

  transcript = signal('');
  reply = signal('');
  targetSeconds = signal(180);
  question = signal('');
  answer = signal('');
  copied = signal(false);

  readonly targets = [
    { seconds: 90, label: '90 seconds' },
    { seconds: 180, label: '3 minutes' },
    { seconds: 300, label: '5 minutes' },
  ];

  canReview = computed(() => this.transcript().trim().length >= MIN_TRANSCRIPT_CHARS);
  reviewing = computed(() => this.runner.isRunning(REVIEW_KEY));
  reviewError = computed(() => this.runner.error(REVIEW_KEY));
  review = computed(() => this.runner.result<PitchReview>(REVIEW_KEY));

  // One run per question, so late feedback never lands under another question.
  private answerKey = computed(() => `pitch:answer:${this.question()}`);
  answering = computed(() => this.runner.isRunning(this.answerKey()));
  answerError = computed(() => this.runner.error(this.answerKey()));
  feedback = computed(() => this.runner.result<PitchAnswerFeedback>(this.answerKey()));

  length = computed(() => {
    const review = this.review();
    if (!review) return '';
    const over = review.estimated_seconds - review.target_seconds;
    const base = `About ${this.clock(review.estimated_seconds)} spoken`;
    return over > 0
      ? `${base}, ${this.clock(over)} over your target`
      : `${base}, within your target`;
  });

  runReview(): void {
    if (!this.canReview() || this.reviewing()) return;
    const reply = this.reply().trim();
    this.runner.clear(REVIEW_KEY);
    this.question.set('');
    this.runner.run(
      REVIEW_KEY,
      this.interview.reviewPitch({
        transcript: this.transcript().trim(),
        target_seconds: this.targetSeconds(),
        ...(reply ? { feedback_received: reply } : {}),
      }),
      (err) => mapLlmError(err, 'Could not review this transcript'),
    );
  }

  practise(question: string): void {
    this.question.set(question);
    this.answer.set('');
    this.runner.clear(this.answerKey());
  }

  runAnswer(): void {
    const answer = this.answer().trim();
    if (!answer || !this.question() || this.answering()) return;
    const transcript = this.transcript().trim();
    this.runner.clear(this.answerKey());
    this.runner.run(
      this.answerKey(),
      this.interview.reviewPitchAnswer({
        question: this.question(),
        answer,
        ...(transcript ? { transcript } : {}),
      }),
      (err) => mapLlmError(err, 'Could not review this answer'),
    );
  }

  async copyScript(script: string): Promise<void> {
    await navigator.clipboard.writeText(script);
    this.copied.set(true);
  }

  private clock(seconds: number): string {
    return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
  }
}
