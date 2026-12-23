import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { OutreachService } from './outreach.service';

describe('OutreachService', () => {
  let service: OutreachService;
  let httpMock: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [OutreachService, provideHttpClient(), provideHttpClientTesting()],
    });
    service = TestBed.inject(OutreachService);
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => httpMock.verify());

  it('generate POSTs /outreach/generate with the request body', () => {
    const body = { application_id: 'app-1', contact_name: 'Jordan', channel: 'LinkedIn' };
    service.generate(body).subscribe();
    const req = httpMock.expectOne('/api/outreach/generate');
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual(body);
    req.flush({ message: 'Hello' });
  });

  it('record POSTs /outreach/record with the request body', () => {
    const body = { application_id: 'app-1', kind: 'sent' as const, message: 'Hi' };
    service.record(body).subscribe();
    const req = httpMock.expectOne('/api/outreach/record');
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual(body);
    req.flush({
      id: 'evt-1',
      application_id: 'app-1',
      kind: 'sent',
      contact_name: null,
      channel: null,
      message: 'Hi',
      created_at: null,
    });
  });

  it('listEvents GETs /outreach/events with the application_id param', () => {
    let result: unknown[] | undefined;
    service.listEvents('app-1').subscribe((events) => (result = events));
    const req = httpMock.expectOne((r) => r.url === '/api/outreach/events');
    expect(req.request.method).toBe('GET');
    expect(req.request.params.get('application_id')).toBe('app-1');
    expect(req.request.params.get('offset')).toBe('0');
    req.flush({ items: [{ id: 'e1' }], total: 1, limit: 100, offset: 0, total_pages: 1 });
    expect(result).toEqual([{ id: 'e1' }]);
  });

  it('listEvents pages through the whole timeline', () => {
    let result: unknown[] | undefined;
    service.listEvents('app-1').subscribe((events) => (result = events));
    const first = httpMock.expectOne(
      (r) => r.url === '/api/outreach/events' && r.params.get('offset') === '0',
    );
    const limit = Number(first.request.params.get('limit'));
    first.flush({
      items: Array.from({ length: limit }, (_, i) => ({ id: `e${i}` })),
      total: limit + 1,
      limit,
      offset: 0,
      total_pages: 2,
    });
    httpMock
      .expectOne(
        (r) => r.url === '/api/outreach/events' && r.params.get('offset') === String(limit),
      )
      .flush({ items: [{ id: 'last' }], total: limit + 1, limit, offset: limit, total_pages: 2 });
    expect(result).toHaveLength(limit + 1);
  });

  it('dueFollowups POSTs /outreach/nudge', () => {
    service.dueFollowups().subscribe();
    const req = httpMock.expectOne('/api/outreach/nudge');
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({});
    req.flush([]);
  });
});
