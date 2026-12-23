import { HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import { ApiClient, API_ROUTES } from '@core/api';
import { AutopilotDraft, AutopilotRunResponse } from '@core/contracts/autopilot.model';
import { Page } from '@core/contracts/page.model';

@Injectable({ providedIn: 'root' })
export class AutopilotService {
  private readonly api = inject(ApiClient);

  /** One page of autopilot drafts, newest first. */
  listDrafts(limit = 20, offset = 0): Observable<Page<AutopilotDraft>> {
    let params = new HttpParams().set('limit', limit);
    if (offset > 0) params = params.set('offset', offset);
    return this.api.get<Page<AutopilotDraft>>(API_ROUTES.autopilot.drafts(), { params });
  }

  run(): Observable<AutopilotRunResponse> {
    return this.api.post<AutopilotRunResponse>(API_ROUTES.autopilot.run(), {});
  }
}
