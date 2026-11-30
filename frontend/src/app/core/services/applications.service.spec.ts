import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { ApplicationsService } from './applications.service';
import { ApplicationListItem } from '@core/contracts/application-list-item.model';
import { PagedResult } from '@core/contracts/paged-result.model';
import { Page } from '@core/contracts/page.model';
import { ApplicationPacket } from '@core/contracts/application-packet.model';

// Spelled out rather than derived from the route table, so a wrong path in
// api-routes.ts fails here instead of agreeing with itself.
const BASE = '/api/applications';

// Wrap rows in the backend's Page envelope; limit/offset are irrelevant here.
function page<T>(items: T[], total: number | string): Page<T> {
  const count = Number(total);
  return { items, total: count, limit: 100, offset: 0, total_pages: Math.ceil(count / 100) };
}

function row(id: number, status = 'saved'): ApplicationListItem {
  return {
    id: `app-${id}`,
    title: `Role ${id}`,
    company: `Company ${id}`,
    status,
    url: null,
    created_at: '2026-01-01T00:00:00Z',
    has_match: false,
    has_optimization: false,
    has_prep: false,
    latest_match_score: null,
    job_id: null,
    notes: null,
    applied_at: null,
    location: null,
    remote_modality: null,
    salary_range: null,
    source: null,
    posted_date: null,
  } as unknown as ApplicationListItem;
}

describe('ApplicationsService', () => {
  let service: ApplicationsService;
  let httpMock: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [ApplicationsService, provideHttpClient(), provideHttpClientTesting()],
    });
    service = TestBed.inject(ApplicationsService);
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => httpMock.verify());

  describe('listPage', () => {
    it('sends the requested limit and offset', () => {
      service.listPage(50, 100).subscribe();

      const req = httpMock.expectOne((r) => r.url === BASE);
      expect(req.request.method).toBe('GET');
      expect(req.request.params.get('limit')).toBe('50');
      expect(req.request.params.get('offset')).toBe('100');
      req.flush(page([], '0'));
    });

    it('reads the total out of the Page envelope', () => {
      let result: PagedResult<ApplicationListItem> | null = null;
      service.listPage(20, 0).subscribe((r) => (result = r));

      httpMock.expectOne((r) => r.url === BASE).flush(page([row(1)], '243'));

      expect(result!.total).toBe(243);
      expect(result!.items).toHaveLength(1);
    });
  });

  describe('listAll', () => {
    // Regression: the old list() took no arguments, so it always fetched the
    // backend's default first page (100) and discarded the server total. Every
    // application past row 100 was silently dropped — and the applications
    // page computes its status-tab badge counts from that truncated set, so
    // the numbers rendered on screen were wrong.
    it('keeps requesting pages until the server total is covered', () => {
      let result: PagedResult<ApplicationListItem> | null = null;
      service.listAll().subscribe((r) => (result = r));

      const first = httpMock.expectOne((r) => r.url === BASE && r.params.get('offset') === '0');
      const pageSize = Number(first.request.params.get('limit'));
      expect(pageSize).toBeGreaterThan(0);
      first.flush(
        page(
          Array.from({ length: pageSize }, (_, i) => row(i)),
          String(pageSize + 30),
        ),
      );

      const second = httpMock.expectOne(
        (r) => r.url === BASE && r.params.get('offset') === String(pageSize),
      );
      second.flush(
        page(
          Array.from({ length: 30 }, (_, i) => row(pageSize + i)),
          String(pageSize + 30),
        ),
      );

      expect(result!.items).toHaveLength(pageSize + 30);
      expect(result!.total).toBe(pageSize + 30);
      // The rows beyond the first page are the ones the old code lost.
      expect(result!.items.at(-1)!.id).toBe(`app-${pageSize + 29}`);
    });

    it('issues a single request when everything fits on one page', () => {
      let result: PagedResult<ApplicationListItem> | null = null;
      service.listAll().subscribe((r) => (result = r));

      httpMock.expectOne((r) => r.url === BASE).flush(page([row(1), row(2)], '2'));

      expect(result!.items).toHaveLength(2);
      httpMock.verify();
    });
  });

  describe('listAllCoverLetters', () => {
    it('walks the cover letter library past the first page', () => {
      const url = `${BASE}/cover-letters`;
      let result: PagedResult<unknown> | null = null;
      service.listAllCoverLetters().subscribe((r) => (result = r));

      const first = httpMock.expectOne((r) => r.url === url && r.params.get('offset') === '0');
      const pageSize = Number(first.request.params.get('limit'));
      first.flush(
        page(
          Array.from({ length: pageSize }, (_, i) => ({ id: `cl-${i}` })),
          String(pageSize + 5),
        ),
      );

      httpMock
        .expectOne((r) => r.url === url && r.params.get('offset') === String(pageSize))
        .flush(
          page(
            Array.from({ length: 5 }, (_, i) => ({ id: `cl-${pageSize + i}` })),
            String(pageSize + 5),
          ),
        );

      expect(result!.items).toHaveLength(pageSize + 5);
    });
  });

  describe('application packets', () => {
    const packet = { id: 'packet-1', application_id: 'app-1' } as ApplicationPacket;

    it('uses the packet review endpoints', () => {
      service.getPacket('app-1').subscribe();
      httpMock
        .expectOne((r) => r.url === `${BASE}/app-1/packet` && r.method === 'GET')
        .flush(packet);

      service.createPacket('app-1').subscribe();
      httpMock
        .expectOne((r) => r.url === `${BASE}/app-1/packet` && r.method === 'POST')
        .flush(packet);

      service.approvePacket('app-1', 'packet-1').subscribe();
      httpMock.expectOne((r) => r.url === `${BASE}/app-1/packet/packet-1/approve`).flush(packet);

      service.revokePacket('app-1', 'packet-1').subscribe();
      httpMock.expectOne((r) => r.url === `${BASE}/app-1/packet/packet-1/revoke`).flush(packet);

      service.restorePacket('app-1', packet).subscribe();
      const restore = httpMock.expectOne(
        (r) => r.url === `${BASE}/app-1/packet/restore` && r.method === 'POST',
      );
      expect(restore.request.body).toEqual(packet);
      restore.flush(packet);
    });

    it('requires explicit deletion confirmation', () => {
      service.remove('app-1').subscribe();
      const request = httpMock.expectOne((r) => r.url === `${BASE}/app-1`);
      expect(request.request.params.get('confirm')).toBe('true');
      request.flush(null);
    });
  });
});
