import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { of, throwError } from 'rxjs';
import { AnalyticsMarketTabComponent } from './analytics-market-tab.component';
import { AnalyticsStore } from '../../analytics.store';
import { MARKET_ROW_CAP } from '../../analytics-row-caps';
import { AnalyticsService } from '../../../../core/services/analytics.service';
import { PortfolioService } from '../../../../core/services/portfolio.service';
import { makeAnalyticsService, makePortfolioService } from '../../testing/analytics-fakes';

describe('AnalyticsMarketTabComponent', () => {
  function mount(
    analyticsService: unknown = makeAnalyticsService(),
    portfolioService: unknown = makePortfolioService(),
  ) {
    TestBed.configureTestingModule({
      imports: [AnalyticsMarketTabComponent],
      providers: [
        provideRouter([]),
        AnalyticsStore,
        { provide: AnalyticsService, useValue: analyticsService },
        { provide: PortfolioService, useValue: portfolioService },
      ],
    });
    const fixture = TestBed.createComponent(AnalyticsMarketTabComponent);
    fixture.detectChanges();
    return fixture;
  }

  it('renders the top skills, no longer buried in a collapsed details block', () => {
    const fixture = mount();
    expect(fixture.nativeElement.textContent).toContain('python');
    expect(fixture.nativeElement.textContent).toContain('Postings per week');
  });

  function marketWithSkills(n: number) {
    return makeAnalyticsService({
      market: () =>
        of({
          remote_mix: {},
          posting_trend: [],
          salary_distribution: null,
          top_skills: Array.from({ length: n }, (_, i) => ({
            skill: `skill-${i}`,
            count: n - i,
            pct: 10,
          })),
        }),
    });
  }

  it('states the cap when the top-skills list is truncated', () => {
    const fixture = mount(marketWithSkills(MARKET_ROW_CAP + 26));
    const el = fixture.nativeElement as HTMLElement;
    const note = el.querySelector('.row-cap-note');
    expect(note?.textContent).toContain(
      `Showing the top ${MARKET_ROW_CAP} of ${MARKET_ROW_CAP + 26} skills.`,
    );
    expect(el.textContent).not.toContain(`skill-${MARKET_ROW_CAP}`);
  });

  it('omits the cap note when every skill fits', () => {
    const fixture = mount(marketWithSkills(MARKET_ROW_CAP));
    expect(fixture.nativeElement.querySelector('.row-cap-note')).toBeNull();
  });

  it('surfaces a section error when market fails', () => {
    const fixture = mount(makeAnalyticsService({ market: () => throwError(() => new Error('x')) }));
    expect(fixture.nativeElement.querySelector('.section-error')).not.toBeNull();
  });
});
