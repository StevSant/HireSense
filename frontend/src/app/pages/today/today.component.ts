import { Component, DestroyRef, OnInit, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { HttpErrorResponse } from '@angular/common/http';
import { DatePipe } from '@angular/common';
import { RouterLink } from '@angular/router';
import { Observable } from 'rxjs';
import { Agenda } from '@core/contracts/agenda.model';
import { AgendaItem } from '@core/contracts/agenda-item.model';
import { AgendaService } from '@core/services/agenda.service';
import { OutreachService } from '@core/services/outreach.service';
import { TrackingService } from '@core/services/tracking.service';
import { saveBlob } from '@core/utils/save-blob';
import { environment } from '../../../environments/environment';
import { agendaAction } from './lib/agenda-action';
import { AGENDA_KIND_LABEL } from './lib/agenda-kind-label';
import { AGENDA_SECTIONS } from './lib/agenda-sections';
import { SETUP_STEP_INFO } from './lib/setup-step-info';

/** The landing page: what to do today, most pressing first. */
@Component({
  selector: 'app-today',
  standalone: true,
  imports: [DatePipe, RouterLink],
  templateUrl: './today.component.html',
  styleUrl: './today.component.scss',
})
export class TodayComponent implements OnInit {
  private agendaService = inject(AgendaService);
  private outreach = inject(OutreachService);
  private tracking = inject(TrackingService);
  private readonly destroyRef = inject(DestroyRef);

  agenda = signal<Agenda | null>(null);
  error = signal('');
  /** Key of the item whose action is in flight, so its buttons lock. */
  busyKey = signal<string | null>(null);

  readonly snoozeDays = environment.agendaSnoozeDays;
  readonly today = new Date();

  sections = computed(() => {
    const items = this.agenda()?.items ?? [];
    return AGENDA_SECTIONS.map((section) => ({
      ...section,
      items: items
        .filter((item) => item.priority === section.priority)
        .map((item) => ({
          item,
          key: this.keyOf(item),
          kindLabel: AGENDA_KIND_LABEL[item.kind],
          action: agendaAction(item),
        })),
    })).filter((section) => section.items.length > 0);
  });

  setupSteps = computed(() =>
    (this.agenda()?.setup ?? []).map((step) => ({ ...step, ...SETUP_STEP_INFO[step.key] })),
  );
  setupPending = computed(() => this.setupSteps().some((step) => !step.done));

  goalPercent = computed(() => {
    const pipeline = this.agenda()?.pipeline;
    if (!pipeline || pipeline.weekly_goal <= 0) return 0;
    return Math.min(100, Math.round((pipeline.applied_last_7_days / pipeline.weekly_goal) * 100));
  });

  hasInterviews = computed(() =>
    (this.agenda()?.items ?? []).some((item) => item.kind === 'interview_upcoming'),
  );

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.error.set('');
    this.agendaService
      .today()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (agenda) => {
          this.agenda.set(agenda);
          this.busyKey.set(null);
        },
        error: (err: HttpErrorResponse) => this.fail(err, 'Could not load your agenda'),
      });
  }

  snooze(item: AgendaItem): void {
    this.act(
      item,
      this.agendaService.snooze(item.application_id, item.kind, this.snoozeDays),
      'Could not snooze this',
    );
  }

  markFollowedUp(item: AgendaItem): void {
    this.act(
      item,
      this.outreach.record({ application_id: item.application_id, kind: 'followed_up' }),
      'Could not record the follow-up',
    );
  }

  /** Rejected is a final status, so ask before moving an application there. */
  close(item: AgendaItem): void {
    if (
      !confirm(
        `Close "${item.title} · ${item.company}"?\n\nIt will be marked as rejected, which is final.`,
      )
    ) {
      return;
    }
    this.act(
      item,
      this.tracking.update(item.application_id, { status: 'rejected' }),
      'Could not close this application',
    );
  }

  exportCalendar(): void {
    this.agendaService
      .downloadCalendar()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (blob) => saveBlob(blob, 'interviews.ics'),
        error: (err: HttpErrorResponse) => this.fail(err, 'Could not export the calendar'),
      });
  }

  private act(item: AgendaItem, request: Observable<unknown>, failure: string): void {
    this.busyKey.set(this.keyOf(item));
    this.error.set('');
    request.pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: () => this.load(),
      error: (err: HttpErrorResponse) => this.fail(err, failure),
    });
  }

  private fail(err: HttpErrorResponse, fallback: string): void {
    const detail: unknown = err?.error?.detail;
    this.error.set(typeof detail === 'string' ? detail : fallback);
    this.busyKey.set(null);
  }

  private keyOf(item: AgendaItem): string {
    return `${item.kind}:${item.interview_id ?? item.application_id}`;
  }
}
