import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { AutopilotService } from './autopilot.service';

describe('AutopilotService', () => {
  let service: AutopilotService;
  let httpMock: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [AutopilotService, provideHttpClient(), provideHttpClientTesting()],
    });
    service = TestBed.inject(AutopilotService);
    httpMock = TestBed.inject(HttpTestingController);
  });
  afterEach(() => httpMock.verify());

  it('lists drafts', () => {
    let result: unknown;
    service.listDrafts().subscribe((r) => (result = r));
    const req = httpMock.expectOne('/api/autopilot/drafts?limit=20');
    expect(req.request.method).toBe('GET');
    req.flush({
      items: [
        {
          id: '1',
          job_id: 'j1',
          application_id: 'a1',
          job_title: 'Dev',
          company: 'Acme',
          status: 'drafted',
          detail: null,
        },
      ],
      total: 1,
      limit: 20,
      offset: 0,
      total_pages: 1,
    });
    expect((result as { items: unknown[] }).items.length).toBe(1);
  });

  it('starts a preparation run', () => {
    let result: unknown;
    service.run().subscribe((r) => (result = r));
    const req = httpMock.expectOne('/api/autopilot/run');
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({});
    req.flush({ status: 'started' });
    expect(result).toEqual({ status: 'started' });
  });
});
