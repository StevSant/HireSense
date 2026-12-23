import { TestBed } from '@angular/core/testing';
import { of, throwError } from 'rxjs';
import { describe, expect, it, vi } from 'vitest';
import { InterviewRound } from '@core/contracts/interview-round.model';
import { AgendaService } from '@core/services/agenda.service';
import { InterviewScheduleComponent } from './interview-schedule.component';

function makeRound(over: Partial<InterviewRound> = {}): InterviewRound {
  return {
    id: 'round-1',
    application_id: 'app-1',
    kind: 'technical',
    scheduled_at: '2026-12-10T15:00:00Z',
    duration_minutes: 60,
    location: null,
    interviewer: null,
    notes: null,
    outcome: 'pending',
    ...over,
  };
}

describe('InterviewScheduleComponent', () => {
  function mount(service: Record<string, unknown> = {}) {
    const api = {
      listInterviews: vi.fn(() => of([makeRound()])),
      scheduleInterview: vi.fn(() =>
        of(makeRound({ id: 'round-0', scheduled_at: '2026-12-01T15:00:00Z' })),
      ),
      setInterviewOutcome: vi.fn(() => of(makeRound({ outcome: 'passed' }))),
      ...service,
    };
    TestBed.configureTestingModule({
      imports: [InterviewScheduleComponent],
      providers: [{ provide: AgendaService, useValue: api }],
    });
    const fixture = TestBed.createComponent(InterviewScheduleComponent);
    fixture.componentRef.setInput('applicationId', 'app-1');
    fixture.detectChanges();
    return { fixture, cmp: fixture.componentInstance, api };
  }

  it('sends the local time as an absolute one, in order, and tells the parent', () => {
    const { cmp, api } = mount();
    const scheduled = vi.fn();
    cmp.scheduled.subscribe(scheduled);
    cmp.when.set('2026-12-01T10:00');

    cmp.submit();

    expect(api.scheduleInterview).toHaveBeenCalledWith(
      expect.objectContaining({
        application_id: 'app-1',
        kind: 'recruiter_screen',
        scheduled_at: new Date('2026-12-01T10:00').toISOString(),
        duration_minutes: 60,
      }),
    );
    expect(cmp.rounds().map((round) => round.id)).toEqual(['round-0', 'round-1']);
    expect(scheduled).toHaveBeenCalled();
  });

  it('asks for a date instead of calling the API without one', () => {
    const { cmp, api } = mount();

    cmp.submit();

    expect(api.scheduleInterview).not.toHaveBeenCalled();
    expect(cmp.error()).toContain('date and time');
  });

  it('restores the previous outcome when saving fails', () => {
    const { cmp } = mount({
      setInterviewOutcome: vi.fn(() => throwError(() => ({ error: { detail: 'nope' } }))),
    });
    const select = { value: 'passed' };

    cmp.setOutcome(cmp.rounds()[0], { target: select } as unknown as Event);

    expect(select.value).toBe('pending');
    expect(cmp.error()).toBe('nope');
  });

  it('shows the saved outcome in the select', () => {
    const { fixture } = mount({
      listInterviews: vi.fn(() => of([makeRound({ outcome: 'failed' })])),
    });

    expect(fixture.nativeElement.querySelector('.round select').value).toBe('failed');
  });
});
