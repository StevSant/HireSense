import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { of, throwError } from 'rxjs';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { Agenda } from '@core/contracts/agenda.model';
import { AgendaItem } from '@core/contracts/agenda-item.model';
import { AgendaService } from '@core/services/agenda.service';
import { OutreachService } from '@core/services/outreach.service';
import { TrackingService } from '@core/services/tracking.service';
import { TodayComponent } from './today.component';

function makeItem(over: Partial<AgendaItem> = {}): AgendaItem {
  return {
    kind: 'follow_up',
    priority: 'normal',
    application_id: 'app-1',
    title: 'Backend Engineer',
    company: 'Acme',
    reason: 'You applied 8 days ago — send a short follow-up',
    since: '2026-12-01T10:00:00Z',
    url: null,
    interview_id: null,
    ...over,
  };
}

function makeAgenda(over: Partial<Agenda> = {}): Agenda {
  return {
    generated_at: '2026-12-09T10:00:00Z',
    items: [],
    pipeline: { applied_last_7_days: 3, weekly_goal: 10, active: 5, interviewing: 1, offers: 0 },
    pending_inbox_signals: 0,
    setup: [
      { key: 'profile', done: true },
      { key: 'jobs', done: true },
      { key: 'application', done: true },
    ],
    ...over,
  };
}

describe('TodayComponent', () => {
  function mount(agenda: Agenda | null) {
    const today = vi.fn(() =>
      agenda ? of(agenda) : throwError(() => ({ error: { detail: 'Agenda is down' } })),
    );
    const snooze = vi.fn(() => of(undefined));
    const record = vi.fn(() => of({}));
    const update = vi.fn(() => of({}));
    TestBed.configureTestingModule({
      imports: [TodayComponent],
      providers: [
        provideRouter([]),
        { provide: AgendaService, useValue: { today, snooze } },
        { provide: OutreachService, useValue: { record } },
        { provide: TrackingService, useValue: { update } },
      ],
    });
    const fixture = TestBed.createComponent(TodayComponent);
    fixture.detectChanges();
    const el: HTMLElement = fixture.nativeElement;
    const click = (label: string) => {
      const button = Array.from(el.querySelectorAll('button')).find((b) =>
        b.textContent?.includes(label),
      );
      if (!button) throw new Error(`No "${label}" button`);
      button.click();
      fixture.detectChanges();
    };
    return { fixture, el, click, today, snooze, record, update };
  }

  afterEach(() => vi.restoreAllMocks());

  it('groups the work by urgency, most pressing first', () => {
    const { el } = mount(
      makeAgenda({
        items: [
          makeItem({ kind: 'offer_decision', priority: 'urgent', application_id: 'app-2' }),
          makeItem(),
        ],
      }),
    );

    const headings = Array.from(el.querySelectorAll('.agenda-section h2')).map((h) =>
      h.textContent?.trim().replace(/\s+/g, ' '),
    );
    expect(headings).toEqual(['Do first 1', 'Next 1']);
  });

  it('links a follow-up to a drafted message for that application', () => {
    const { el } = mount(makeAgenda({ items: [makeItem()] }));

    expect(el.querySelector('.item-actions a')?.getAttribute('href')).toBe(
      '/dashboard/outreach?application_id=app-1',
    );
  });

  it('records a follow-up the user already sent and refreshes', () => {
    const { click, record, today } = mount(makeAgenda({ items: [makeItem()] }));

    click('I already sent it');

    expect(record).toHaveBeenCalledWith({ application_id: 'app-1', kind: 'followed_up' });
    expect(today).toHaveBeenCalledTimes(2);
  });

  it('snoozes an item', () => {
    const { click, snooze } = mount(makeAgenda({ items: [makeItem()] }));

    click('Snooze');

    expect(snooze).toHaveBeenCalledWith('app-1', 'follow_up', 3);
  });

  it('closes a silent application only after confirmation', () => {
    const agenda = makeAgenda({ items: [makeItem({ kind: 'no_response', priority: 'low' })] });
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
    const { click, update } = mount(agenda);

    click('Close it');
    expect(update).not.toHaveBeenCalled();

    confirm.mockReturnValue(true);
    click('Close it');
    expect(update).toHaveBeenCalledWith('app-1', { status: 'rejected' });
  });

  it('shows the setup steps, linking only the ones left to do', () => {
    const { el } = mount(
      makeAgenda({
        setup: [
          { key: 'profile', done: true },
          { key: 'jobs', done: false },
          { key: 'application', done: false },
        ],
      }),
    );

    const links = Array.from(el.querySelectorAll('.setup a')).map((a) => a.getAttribute('href'));
    expect(links).toEqual(['/dashboard/ingestion', '/dashboard/applications']);
    expect(el.querySelector('.caught-up')).toBeNull();
  });

  it('says so when nothing needs attention', () => {
    const { el } = mount(makeAgenda());

    expect(el.querySelector('.setup')).toBeNull();
    expect(el.querySelector('.caught-up')?.textContent).toContain("You're all caught up");
  });

  it('shows why the agenda could not load', () => {
    const { el } = mount(null);

    expect(el.querySelector('.alert-error')?.textContent).toContain('Agenda is down');
    expect(el.textContent).not.toContain('Loading');
  });
});
