import { Injectable, inject } from '@angular/core';
import { HttpParams } from '@angular/common/http';
import { Observable, map } from 'rxjs';
import { ApiClient, API_ROUTES } from '@core/api';
import { OutreachEvent } from '@core/contracts/outreach-event.model';
import { OutreachNudge } from '@core/contracts/outreach-nudge.model';
import { GenerateRequest } from '@core/contracts/generate-request.model';
import { GenerateResponse } from '@core/contracts/generate-response.model';
import { RecordRequest } from '@core/contracts/record-request.model';
import { Page } from '@core/contracts/page.model';
import { fetchAllPages } from '../utils/fetch-all-pages';

@Injectable({ providedIn: 'root' })
export class OutreachService {
  private api = inject(ApiClient);

  generate(req: GenerateRequest): Observable<GenerateResponse> {
    return this.api.post<GenerateResponse>(API_ROUTES.outreach.generate(), req);
  }

  record(req: RecordRequest): Observable<OutreachEvent> {
    return this.api.post<OutreachEvent>(API_ROUTES.outreach.record(), req);
  }

  /** One page of an application's outreach events with the server total. */
  listEventsPage(
    applicationId: string,
    limit: number,
    offset: number,
  ): Observable<Page<OutreachEvent>> {
    const params = new HttpParams()
      .set('application_id', applicationId)
      .set('limit', limit)
      .set('offset', offset);
    return this.api.get<Page<OutreachEvent>>(API_ROUTES.outreach.events(), { params });
  }

  /** The application's full outreach timeline, walked page by page. */
  listEvents(applicationId: string): Observable<OutreachEvent[]> {
    return fetchAllPages((limit, offset) => this.listEventsPage(applicationId, limit, offset)).pipe(
      map((page) => page.items),
    );
  }

  dueFollowups(): Observable<OutreachNudge[]> {
    return this.api.post<OutreachNudge[]>(API_ROUTES.outreach.nudge(), {});
  }
}
