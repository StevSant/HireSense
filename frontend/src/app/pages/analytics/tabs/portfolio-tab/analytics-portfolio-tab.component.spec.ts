import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { of } from 'rxjs';
import { AnalyticsPortfolioTabComponent } from './analytics-portfolio-tab.component';
import { AnalyticsStore } from '../../analytics.store';
import { ENGAGEMENT_ROW_CAP } from '../../analytics-row-caps';
import { AnalyticsService } from '../../../../core/services/analytics.service';
import { PortfolioService } from '../../../../core/services/portfolio.service';
import { makeAnalyticsService, makePortfolioService } from '../../testing/analytics-fakes';

describe('AnalyticsPortfolioTabComponent', () => {
  function mount(
    analyticsService: unknown = makeAnalyticsService(),
    portfolioService: unknown = makePortfolioService(),
  ) {
    TestBed.configureTestingModule({
      imports: [AnalyticsPortfolioTabComponent],
      providers: [
        provideRouter([]),
        AnalyticsStore,
        { provide: AnalyticsService, useValue: analyticsService },
        { provide: PortfolioService, useValue: portfolioService },
      ],
    });
    const fixture = TestBed.createComponent(AnalyticsPortfolioTabComponent);
    fixture.detectChanges();
    return fixture;
  }

  const VISITS = {
    configured: true,
    visits: [
      {
        ref: 'r1',
        application_id: null,
        page_views: 4,
        cv_downloads: 1,
        last_seen: '2026-06-01T00:00:00Z',
        organization: 'Acme',
        country: null,
      },
    ],
  };

  it('renders a row per visit when configured', () => {
    const fixture = mount(
      makeAnalyticsService(),
      makePortfolioService(() => of(VISITS)),
    );
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelectorAll('.engagement-row').length).toBe(1);
    expect(el.textContent).toContain('4 views');
  });

  it('states the cap when more visits exist than are shown', () => {
    const visits = Array.from({ length: ENGAGEMENT_ROW_CAP + 5 }, (_, i) => ({
      ...VISITS.visits[0],
      ref: `r${i}`,
    }));
    const fixture = mount(
      makeAnalyticsService(),
      makePortfolioService(() => of({ configured: true, visits })),
    );
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelectorAll('.engagement-row').length).toBe(ENGAGEMENT_ROW_CAP);
    expect(el.querySelector('.row-cap-note')?.textContent).toContain(
      `Showing the ${ENGAGEMENT_ROW_CAP} most recent of ${ENGAGEMENT_ROW_CAP + 5} visits.`,
    );
  });

  it('omits the cap note when every visit fits', () => {
    const fixture = mount(
      makeAnalyticsService(),
      makePortfolioService(() => of(VISITS)),
    );
    expect(fixture.nativeElement.querySelector('.row-cap-note')).toBeNull();
  });

  // The tab is part of the static hub bar, so it always renders; when portfolio
  // tracking is off it explains itself instead of showing an empty card.
  it('explains itself instead of rendering rows when tracking is unconfigured', () => {
    const fixture = mount();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelectorAll('.engagement-row').length).toBe(0);
    expect(el.textContent).toContain("isn't configured");
  });
});
