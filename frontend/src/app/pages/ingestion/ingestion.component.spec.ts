import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { IngestionComponent } from './ingestion.component';
import { environment } from '../../../environments/environment';

const jobsPayload = (
  connectionsByJob: Record<string, number> = {},
  jobOverrides: Record<string, unknown> = {},
) => ({
  jobs: [
    {
      id: 'job-1',
      title: 'Engineer',
      company: 'Acme',
      description: 'Build things.',
      skills: ['python'],
      location: 'Remote',
      salary_range: null,
      source: 'remotive',
      source_type: 'feed',
      platform: null,
      categories: [],
      department: null,
      url: 'https://example.com/job-1',
      posted_date: null,
      match_score: 0.8,
      llm_score: 0.8,
      verdict: 'strong',
      reasons: [],
      dealbreakers: [],
      status: 'open',
      ...jobOverrides,
    },
  ],
  total: 1,
  page: 1,
  page_size: 20,
  total_pages: 1,
  connections_by_job: connectionsByJob,
});

function flushBootstrapGets(mock: HttpTestingController): void {
  mock
    .match((r) => r.url === `${environment.apiUrl}/ingestion/portals`)
    .forEach((r) => r.flush([]));
  mock
    .match((r) => r.url === `${environment.apiUrl}/ingestion/sources`)
    .forEach((r) =>
      r.flush({
        sources: [
          {
            capabilities: {
              source: 'remotive',
              display_name: 'Remotive',
              source_type: 'api',
              integration: 'official_api',
              enabled_by_default: true,
              requires_credentials: false,
              supports_keyword_search: true,
              supports_location_search: false,
              supports_remote_filter: false,
              supports_pagination: false,
              provides_salary: true,
              provides_equity: false,
              provides_company_metadata: false,
              provides_technology_tags: true,
              snapshot_source: false,
              reliable_closure_detection: false,
              closure_strategy: 'url_probe',
              limitations: '',
            },
            enabled: true,
            wired: true,
          },
        ],
      }),
    );
  mock
    .match((r) => r.url === `${environment.apiUrl}/ingestion/sources/health`)
    .forEach((r) => r.flush({ sources: [] }));
}

describe('IngestionComponent — connections badge', () => {
  let httpMock: HttpTestingController;

  beforeEach(async () => {
    TestBed.resetTestingModule();
    localStorage.clear();
    await TestBed.configureTestingModule({
      imports: [IngestionComponent],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => httpMock.verify());

  it('renders the connections badge for a job present in connections_by_job', () => {
    const fixture = TestBed.createComponent(IngestionComponent);
    fixture.detectChanges();

    flushBootstrapGets(httpMock);

    // <app-job-filters>'s guaranteed single initial emission is the only
    // source of the first load (see the loadJobs$ comment in
    // ingestion.store.ts) — exactly one request, nothing to cancel.
    const jobReqs = httpMock.match((r) => r.url === `${environment.apiUrl}/ingestion/jobs`);
    expect(jobReqs.length).toBe(1);
    jobReqs[0].flush(jobsPayload({ 'job-1': 3 }));

    fixture.detectChanges();

    const badge = (fixture.nativeElement as HTMLElement).querySelector('.connections-badge');
    expect(badge).toBeTruthy();
    expect(badge!.textContent?.trim()).toContain('3');
    expect(badge!.getAttribute('title')).toContain('3 LinkedIn connections');
  });

  it('says when the user already applied to the company', () => {
    const fixture = TestBed.createComponent(IngestionComponent);
    fixture.detectChanges();
    flushBootstrapGets(httpMock);
    httpMock
      .expectOne((r) => r.url === `${environment.apiUrl}/ingestion/jobs`)
      .flush({
        ...jobsPayload(),
        prior_applications_by_job: {
          'job-1': {
            title: 'Python Developer',
            status: 'rejected',
            applied_at: '2026-08-23T12:00:00Z',
          },
        },
      });

    fixture.detectChanges();

    const note = (fixture.nativeElement as HTMLElement).querySelector('.prior-application');
    expect(note?.textContent?.trim()).toBe('Applied Aug 23, 2026 · rejected');
    expect(note?.getAttribute('title')).toContain('Python Developer');
  });

  it('cancels the in-flight job request when a newer one starts (last wins)', () => {
    const fixture = TestBed.createComponent(IngestionComponent);
    const component = fixture.componentInstance;
    fixture.detectChanges();

    flushBootstrapGets(httpMock);
    // Drain the single initial load issued by <app-job-filters>'s emission.
    httpMock.match((r) => r.url === `${environment.apiUrl}/ingestion/jobs`)[0].flush(jobsPayload());

    // Two rapid loads: the first must be cancelled by switchMap, the second wins.
    component.loadJobs();
    component.loadJobs();
    const reqs = httpMock.match((r) => r.url === `${environment.apiUrl}/ingestion/jobs`);
    expect(reqs.length).toBe(2);
    expect(reqs[0].cancelled).toBe(true);
    expect(reqs[1].cancelled).toBe(false);

    reqs[1].flush(jobsPayload({ 'job-1': 5 }));
    fixture.detectChanges();
    expect(component.jobs().length).toBe(1);
    expect(component.loading()).toBe(false);
  });
});

describe('IngestionComponent — fetch completion feedback', () => {
  let httpMock: HttpTestingController;

  beforeEach(async () => {
    TestBed.resetTestingModule();
    localStorage.clear();
    await TestBed.configureTestingModule({
      imports: [IngestionComponent],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => httpMock.verify());

  it('reports new jobs and reloads the saved list before scoring after fetch completes', () => {
    const fixture = TestBed.createComponent(IngestionComponent);
    const component = fixture.componentInstance;
    fixture.detectChanges();

    flushBootstrapGets(httpMock);
    httpMock.match((r) => r.url === `${environment.apiUrl}/ingestion/jobs`)[0].flush(jobsPayload());

    component.fetchJobs();
    httpMock.expectOne(`${environment.apiUrl}/ingestion/fetch`).flush({ count: 3, jobs: [] });

    const reload = httpMock.expectOne(
      (r) =>
        r.url === `${environment.apiUrl}/ingestion/jobs` && r.params.get('rescore') === 'false',
    );
    reload.flush(jobsPayload());
    httpMock
      .expectOne(
        (r) => r.url === `${environment.apiUrl}/ingestion/jobs` && !r.params.has('rescore'),
      )
      .flush(jobsPayload());

    expect(component.fetching()).toBe(false);
    expect(component.fetchNotice()).toContain('3 new job(s)');
  });
});
describe('IngestionComponent — exactly one initial job request', () => {
  let httpMock: HttpTestingController;

  beforeEach(async () => {
    TestBed.resetTestingModule();
    localStorage.clear();
    await TestBed.configureTestingModule({
      imports: [IngestionComponent],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    localStorage.clear();
    httpMock.verify();
  });

  it('fires exactly one request when no location is stored', () => {
    const fixture = TestBed.createComponent(IngestionComponent);
    fixture.detectChanges();
    flushBootstrapGets(httpMock);

    const jobReqs = httpMock.match((r) => r.url === `${environment.apiUrl}/ingestion/jobs`);
    expect(jobReqs.length).toBe(1);
    expect(jobReqs[0].cancelled).toBeFalsy();
    jobReqs[0].flush(jobsPayload());
  });

  it('fires exactly one request, carrying the restored filter, when a location is stored', () => {
    localStorage.setItem('hiresense.user_location', 'Chile');
    localStorage.setItem('hiresense.strict_location_match', 'true');

    const fixture = TestBed.createComponent(IngestionComponent);
    fixture.detectChanges();
    flushBootstrapGets(httpMock);

    const jobReqs = httpMock.match((r) => r.url === `${environment.apiUrl}/ingestion/jobs`);
    expect(jobReqs.length).toBe(1);
    expect(jobReqs[0].cancelled).toBeFalsy();
    expect(jobReqs[0].request.params.get('user_location')).toBe('Chile');
    expect(jobReqs[0].request.params.get('strict_location')).toBe('true');
    jobReqs[0].flush(jobsPayload());
  });
});

describe('IngestionComponent — visibility-gated revalidation poll', () => {
  let httpMock: HttpTestingController;
  let originalVisibility: PropertyDescriptor | undefined;

  beforeEach(async () => {
    TestBed.resetTestingModule();
    localStorage.clear();
    vi.useFakeTimers();
    originalVisibility = Object.getOwnPropertyDescriptor(document, 'visibilityState');
    await TestBed.configureTestingModule({
      imports: [IngestionComponent],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    httpMock.verify();
    vi.useRealTimers();
    if (originalVisibility) {
      Object.defineProperty(document, 'visibilityState', originalVisibility);
    }
  });

  function setVisibility(state: 'visible' | 'hidden'): void {
    Object.defineProperty(document, 'visibilityState', { value: state, configurable: true });
  }

  function jobsReqs(mock: HttpTestingController) {
    return mock.match((r) => r.url === `${environment.apiUrl}/ingestion/jobs`);
  }

  function statusReqs(mock: HttpTestingController) {
    return mock.match((r) => r.url === `${environment.apiUrl}/ingestion/revalidate/status`);
  }

  it('skips poll ticks while the tab is hidden and resumes once visible', () => {
    const fixture = TestBed.createComponent(IngestionComponent);
    const component = fixture.componentInstance;
    fixture.detectChanges();

    flushBootstrapGets(httpMock);
    jobsReqs(httpMock)[0].flush(jobsPayload());

    component.revalidate();
    httpMock
      .expectOne(`${environment.apiUrl}/ingestion/revalidate`)
      .flush({ started: true, closed: 0, closed_ids: [] });
    // revalidate()'s own immediate reload of the visible page.
    jobsReqs(httpMock)[0].flush(jobsPayload());

    // The poll now reads the cheap sweep-status endpoint, not the scored feed.
    setVisibility('hidden');
    vi.advanceTimersByTime(environment.closureRevalidatePollMs);
    expect(statusReqs(httpMock).length).toBe(0);
    expect(jobsReqs(httpMock).length).toBe(0);

    setVisibility('visible');
    vi.advanceTimersByTime(environment.closureRevalidatePollMs);
    const polled = statusReqs(httpMock);
    expect(polled.length).toBe(1);
    // A moved closed count is what earns a re-read of the page.
    polled[0].flush({ sweeping: false, checked: 40, total: 40, closed: 2 });
    const reread = jobsReqs(httpMock);
    expect(reread.length).toBe(1);
    reread[0].flush(jobsPayload());
  });
});

describe('IngestionComponent — apply-access marker', () => {
  let httpMock: HttpTestingController;

  beforeEach(async () => {
    TestBed.resetTestingModule();
    localStorage.clear();
    await TestBed.configureTestingModule({
      imports: [IngestionComponent],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => httpMock.verify());

  function renderWith(jobOverrides: Record<string, unknown>): HTMLElement {
    const fixture = TestBed.createComponent(IngestionComponent);
    fixture.detectChanges();
    flushBootstrapGets(httpMock);
    httpMock
      .match((r) => r.url === `${environment.apiUrl}/ingestion/jobs`)[0]
      .flush(jobsPayload({}, jobOverrides));
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('marks a free-account wall without the paid styling', () => {
    const marker = renderWith({
      source: 'weworkremotely',
      apply_access: 'account_required',
    }).querySelector('.apply-wall');

    expect(marker).toBeTruthy();
    expect(marker!.classList.contains('apply-wall--paid')).toBe(false);
    expect(marker!.getAttribute('title')).toContain('free account');
  });

  it('leaves an unwalled listing unmarked', () => {
    expect(renderWith({ apply_access: 'direct' }).querySelector('.apply-wall')).toBeNull();
  });

  it('points View at the direct apply URL when the board gave us one', () => {
    const link = renderWith({
      preferred_apply_url: 'https://job-boards.greenhouse.io/acme/jobs/9',
    }).querySelector('.actions-cell a.link');

    expect(link!.getAttribute('href')).toBe('https://job-boards.greenhouse.io/acme/jobs/9');
  });

  it('falls back to the listing URL when there is no direct apply URL', () => {
    const link = renderWith({}).querySelector('.actions-cell a.link');

    expect(link!.getAttribute('href')).toBe('https://example.com/job-1');
  });
});
