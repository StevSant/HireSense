import { Component, DestroyRef, effect, inject, input, output, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { HttpErrorResponse } from '@angular/common/http';
import { DatePipe } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { AgendaService } from '@core/services/agenda.service';
import { InterviewKind } from '@core/contracts/interview-kind.model';
import { InterviewOutcome } from '@core/contracts/interview-outcome.model';
import { InterviewRound } from '@core/contracts/interview-round.model';
import { INTERVIEW_KIND_OPTIONS } from '@core/utils/interview-kind-options';
import { saveBlob } from '@core/utils/save-blob';

const DEFAULT_DURATION_MINUTES = 60;

/** The interview rounds of one application: book, record the outcome, export. */
@Component({
  selector: 'app-interview-schedule',
  standalone: true,
  imports: [DatePipe, FormsModule],
  templateUrl: './interview-schedule.component.html',
  styleUrl: './interview-schedule.component.scss',
})
export class InterviewScheduleComponent {
  private service = inject(AgendaService);
  private readonly destroyRef = inject(DestroyRef);

  applicationId = input.required<string>();
  /** Booking a round can move the application to "interviewing". */
  scheduled = output<void>();

  rounds = signal<InterviewRound[]>([]);
  loading = signal(true);
  saving = signal(false);
  error = signal('');
  showForm = signal(false);

  kind = signal<InterviewKind>('recruiter_screen');
  when = signal('');
  duration = signal<number | null>(DEFAULT_DURATION_MINUTES);
  location = signal('');
  interviewer = signal('');
  notes = signal('');

  readonly kinds = INTERVIEW_KIND_OPTIONS;
  readonly outcomes: readonly { value: InterviewOutcome; label: string }[] = [
    { value: 'pending', label: 'Waiting' },
    { value: 'passed', label: 'Passed' },
    { value: 'failed', label: 'Not selected' },
    { value: 'cancelled', label: 'Cancelled' },
  ];

  constructor() {
    effect(() => this.load(this.applicationId()));
  }

  kindLabel(kind: InterviewKind): string {
    return this.kinds.find((option) => option.value === kind)?.label ?? kind;
  }

  isLink(location: string | null): boolean {
    return /^https?:\/\//i.test(location ?? '');
  }

  submit(): void {
    const start = new Date(this.when());
    if (!this.when() || Number.isNaN(start.getTime())) {
      this.error.set('Pick a date and time for the interview');
      return;
    }
    this.saving.set(true);
    this.error.set('');
    this.service
      .scheduleInterview({
        application_id: this.applicationId(),
        kind: this.kind(),
        // The input is in the user's local time; the API wants an offset.
        scheduled_at: start.toISOString(),
        duration_minutes: this.duration() ?? DEFAULT_DURATION_MINUTES,
        location: this.location().trim() || undefined,
        interviewer: this.interviewer().trim() || undefined,
        notes: this.notes().trim() || undefined,
      })
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (round) => {
          this.rounds.update((rounds) =>
            [...rounds, round].sort(
              (a, b) => Date.parse(a.scheduled_at) - Date.parse(b.scheduled_at),
            ),
          );
          this.saving.set(false);
          this.resetForm();
          this.scheduled.emit();
        },
        error: (err: HttpErrorResponse) => {
          this.saving.set(false);
          this.fail(err, 'Could not schedule the interview');
        },
      });
  }

  setOutcome(round: InterviewRound, event: Event): void {
    const select = event.target as HTMLSelectElement;
    this.error.set('');
    this.service
      .setInterviewOutcome(round.id, select.value as InterviewOutcome)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (updated) =>
          this.rounds.update((rounds) => rounds.map((r) => (r.id === updated.id ? updated : r))),
        error: (err: HttpErrorResponse) => {
          select.value = round.outcome;
          this.fail(err, 'Could not save the outcome');
        },
      });
  }

  remove(round: InterviewRound): void {
    if (!confirm(`Delete the ${this.kindLabel(round.kind)} interview?`)) return;
    this.error.set('');
    this.service
      .deleteInterview(round.id)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: () => this.rounds.update((rounds) => rounds.filter((r) => r.id !== round.id)),
        error: (err: HttpErrorResponse) => this.fail(err, 'Could not delete the interview'),
      });
  }

  addToCalendar(round: InterviewRound): void {
    this.service
      .downloadCalendar(round.id)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (blob) => saveBlob(blob, `interview-${round.kind}.ics`),
        error: (err: HttpErrorResponse) => this.fail(err, 'Could not create the calendar file'),
      });
  }

  private load(applicationId: string): void {
    this.loading.set(true);
    this.service
      .listInterviews(applicationId)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (rounds) => {
          this.rounds.set(rounds);
          this.loading.set(false);
        },
        error: (err: HttpErrorResponse) => {
          this.loading.set(false);
          this.fail(err, 'Could not load the interviews');
        },
      });
  }

  private resetForm(): void {
    this.showForm.set(false);
    this.when.set('');
    this.duration.set(DEFAULT_DURATION_MINUTES);
    this.location.set('');
    this.interviewer.set('');
    this.notes.set('');
  }

  private fail(err: HttpErrorResponse, fallback: string): void {
    const detail: unknown = err?.error?.detail;
    this.error.set(typeof detail === 'string' ? detail : fallback);
  }
}
