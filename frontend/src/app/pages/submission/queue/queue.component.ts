import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  OnInit,
  inject,
  signal,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { SubmissionService } from '../../../core/services/submission.service';
import { SubmissionAttempt } from '@core/contracts/submission.model';
import { UNLABELLED_FIELDS_QUESTION_PREFIX } from './unlabelled-fields-question-prefix';

@Component({
  selector: 'app-submission-queue',
  standalone: true,
  imports: [FormsModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './queue.component.html',
  styleUrl: './queue.component.scss',
})
export class QueueComponent implements OnInit {
  private readonly service = inject(SubmissionService);
  private readonly destroyRef = inject(DestroyRef);

  readonly attempts = signal<SubmissionAttempt[]>([]);
  readonly loading = signal(false);
  readonly error = signal('');
  readonly notice = signal('');
  readonly expandedId = signal<string | null>(null);
  readonly busyId = signal<string | null>(null);

  /**
   * Draft answers keyed by attempt id, then by the field the agent could not
   * ground. Held here rather than in the template so an in-progress answer
   * survives a list refresh.
   */
  readonly answers = signal<Record<string, Record<string, string>>>({});

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.loading.set(true);
    this.error.set('');
    this.service
      .listAttempts('escalated')
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (attempts) => {
          this.attempts.set(attempts);
          this.offerDrafts(attempts);
          this.loading.set(false);
        },
        error: (err) => {
          this.loading.set(false);
          this.error.set(err?.error?.detail ?? 'Could not load the review queue.');
        },
      });
  }

  toggle(attemptId: string): void {
    this.expandedId.update((current) => (current === attemptId ? null : attemptId));
  }

  answerFor(attemptId: string, field: string): string {
    return this.answers()[attemptId]?.[field] ?? '';
  }

  setAnswer(attemptId: string, field: string, value: string): void {
    this.answers.update((all) => ({
      ...all,
      [attemptId]: { ...(all[attemptId] ?? {}), [field]: value },
    }));
  }

  /**
   * True when submit was clicked (or announced) before this escalation, so the
   * form may already be with the employer. Mirrors the backend's
   * `SubmissionAttempt.may_have_been_submitted`.
   */
  mayHaveBeenSubmitted(attempt: SubmissionAttempt): boolean {
    return Boolean(attempt.evidence?.['submit_clicked'] || attempt.evidence?.['submit_intent_at']);
  }

  /** True for the backend's unlabelled-fields placeholder, which is not a profile question. */
  isPlaceholder(field: string): boolean {
    return field.startsWith(UNLABELLED_FIELDS_QUESTION_PREFIX);
  }

  /** The text to show for a field: the placeholder loses its machine-readable prefix. */
  questionText(field: string): string {
    return this.isPlaceholder(field)
      ? field.slice(UNLABELLED_FIELDS_QUESTION_PREFIX.length).trim()
      : field;
  }

  /** The agent's own unsent answer to a question, if it wrote one. */
  draftFor(attempt: SubmissionAttempt, field: string): string {
    return attempt.evidence?.drafts?.[field] ?? '';
  }

  /** The dropdown's options, or none when the question takes free text. */
  optionsFor(attempt: SubmissionAttempt, field: string): string[] {
    return attempt.evidence?.options?.[field] ?? [];
  }

  /** Start each answer from the agent's draft, without replacing anything typed. */
  private offerDrafts(attempts: SubmissionAttempt[]): void {
    this.answers.update((all) => {
      const next = { ...all };
      for (const attempt of attempts) {
        next[attempt.id] = { ...(attempt.evidence?.drafts ?? {}), ...(all[attempt.id] ?? {}) };
      }
      return next;
    });
  }

  canResume(attempt: SubmissionAttempt): boolean {
    const given = this.answers()[attempt.id] ?? {};
    return attempt.escalated_fields.every((field) => (given[field] ?? '').trim().length > 0);
  }

  resume(attempt: SubmissionAttempt): void {
    const given = this.answers()[attempt.id] ?? {};
    this.busyId.set(attempt.id);
    this.error.set('');
    this.notice.set('');
    this.service
      .resume(attempt.id, given)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: () => {
          this.busyId.set(null);
          const savesAnswers = attempt.escalated_fields.some((field) => !this.isPlaceholder(field));
          this.notice.set(
            savesAnswers
              ? 'Queued for another attempt. Your answers were saved to your profile, so this question will not be asked again.'
              : 'Queued for another attempt.',
          );
          this.clearAnswers(attempt.id);
          this.load();
        },
        error: (err) => {
          this.busyId.set(null);
          this.error.set(err?.error?.detail ?? 'Could not resume this application.');
        },
      });
  }

  abandon(attempt: SubmissionAttempt): void {
    this.busyId.set(attempt.id);
    this.error.set('');
    this.notice.set('');
    this.service
      .abandon(attempt.id)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: () => {
          this.busyId.set(null);
          this.notice.set('Application abandoned. It will not be submitted.');
          this.clearAnswers(attempt.id);
          this.load();
        },
        error: (err) => {
          this.busyId.set(null);
          this.error.set(err?.error?.detail ?? 'Could not abandon this application.');
        },
      });
  }

  private clearAnswers(attemptId: string): void {
    this.answers.update((all) => {
      const next = { ...all };
      delete next[attemptId];
      return next;
    });
  }
}
