import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { beforeEach, describe, expect, it } from 'vitest';
import { AgendaService } from './agenda.service';

describe('AgendaService', () => {
  let service: AgendaService;
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    service = TestBed.inject(AgendaService);
    http = TestBed.inject(HttpTestingController);
  });

  it('snoozes with the API field names', () => {
    service.snooze('app-1', 'follow_up', 3).subscribe();

    const request = http.expectOne('/api/agenda/snooze');
    expect(request.request.body).toEqual({ application_id: 'app-1', kind: 'follow_up', days: 3 });
    request.flush(null);
  });

  it('exports one interview or all of them', () => {
    service.downloadCalendar('round-1').subscribe();
    service.downloadCalendar().subscribe();

    http.expectOne('/api/agenda/interviews/round-1/calendar.ics').flush(new Blob());
    http.expectOne('/api/agenda/interviews/calendar.ics').flush(new Blob());
  });

  it('lists the interviews of one application', () => {
    service.listInterviews('app-1').subscribe();

    http.expectOne('/api/agenda/interviews?application_id=app-1').flush([]);
  });
});
