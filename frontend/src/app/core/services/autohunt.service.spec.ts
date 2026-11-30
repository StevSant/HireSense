import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { AutohuntService } from './autohunt.service';
import { Digest } from '@core/contracts/digest.model';

function makeDigest(over: Partial<Digest> = {}): Digest {
  return {
    id: 'dig-1',
    created_at: '2026-06-07T00:00:00Z',
    cutoff_at: '2026-06-06T00:00:00Z',
    job_count: 1,
    entries: [
      { job_id: 'job-1', title: 'Backend Engineer', company: 'Acme', url: null, score: 0.87 },
    ],
    ...over,
  };
}

describe('AutohuntService', () => {
  let service: AutohuntService;
  let httpMock: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [AutohuntService, provideHttpClient(), provideHttpClientTesting()],
    });
    service = TestBed.inject(AutohuntService);
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => httpMock.verify());

  it('latest GETs /autohunt/digests/latest and returns the digest on 200', () => {
    const digest = makeDigest();
    let result: Digest | null | undefined;
    service.latest().subscribe((d) => (result = d));

    const req = httpMock.expectOne('/api/autohunt/digests/latest');
    expect(req.request.method).toBe('GET');
    req.flush(digest);

    expect(result).toEqual(digest);
  });

  it('latest maps a 204 No Content to null', () => {
    let result: Digest | null | undefined;
    service.latest().subscribe((d) => (result = d));

    const req = httpMock.expectOne('/api/autohunt/digests/latest');
    expect(req.request.method).toBe('GET');
    req.flush(null, { status: 204, statusText: 'No Content' });

    expect(result).toBeNull();
  });

  it('listRecent GETs /autohunt/digests with the limit param', () => {
    service.listRecent().subscribe();
    const req = httpMock.expectOne((r) => r.url === '/api/autohunt/digests');
    expect(req.request.method).toBe('GET');
    expect(req.request.params.get('limit')).toBe('20');
    expect(req.request.params.has('offset')).toBe(false);
    req.flush({ items: [], total: 0, limit: 20, offset: 0, total_pages: 0 });
  });

  it('listRecent honors a custom limit', () => {
    service.listRecent(5).subscribe();
    const req = httpMock.expectOne((r) => r.url === '/api/autohunt/digests');
    expect(req.request.params.get('limit')).toBe('5');
    req.flush({ items: [], total: 0, limit: 5, offset: 0, total_pages: 0 });
  });

  it('listRecent sends an offset to reach older digests', () => {
    service.listRecent(5, undefined, 10).subscribe();
    const req = httpMock.expectOne((r) => r.url === '/api/autohunt/digests');
    expect(req.request.params.get('offset')).toBe('10');
    req.flush({ items: [], total: 12, limit: 5, offset: 10, total_pages: 3 });
  });

  it('run POSTs /autohunt/run with an empty body', () => {
    const digest = makeDigest();
    let result: Digest | undefined;
    service.run().subscribe((d) => (result = d));

    const req = httpMock.expectOne('/api/autohunt/run');
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({});
    req.flush(digest);

    expect(result).toEqual(digest);
  });
});
