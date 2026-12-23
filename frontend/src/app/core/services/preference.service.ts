import { Injectable } from '@angular/core';
import { HttpParams } from '@angular/common/http';
import { Observable, map } from 'rxjs';
import { ApiClient, API_ROUTES } from '@core/api';
import { FeedbackKind } from '@core/contracts/feedback-kind.model';
import { FeedbackSignal } from '@core/contracts/feedback-signal.model';
import { PreferenceExplanation } from '@core/contracts/preference-explanation.model';
import { Page } from '@core/contracts/page.model';
import { fetchAllPages } from '../utils/fetch-all-pages';

@Injectable({ providedIn: 'root' })
export class PreferenceService {
  constructor(private api: ApiClient) {}

  /** `jobId` must be a UUID string; the backend rejects non-UUID values with HTTP 422. */
  submitFeedback(jobId: string, kind: FeedbackKind): Observable<FeedbackSignal> {
    return this.api.post<FeedbackSignal>(API_ROUTES.preference.feedback(), {
      job_id: jobId,
      kind,
    });
  }

  explain(): Observable<PreferenceExplanation> {
    return this.api.get<PreferenceExplanation>(API_ROUTES.preference.explain());
  }

  /** One page of recorded feedback signals with the server total. */
  signalsPage(limit: number, offset: number): Observable<Page<FeedbackSignal>> {
    return this.api.get<Page<FeedbackSignal>>(API_ROUTES.preference.signals(), {
      params: new HttpParams().set('limit', limit).set('offset', offset),
    });
  }

  /** Every feedback signal, walked page by page. */
  signals(): Observable<FeedbackSignal[]> {
    return fetchAllPages((limit, offset) => this.signalsPage(limit, offset)).pipe(
      map((page) => page.items),
    );
  }

  reset(): Observable<void> {
    return this.api.post<void>(API_ROUTES.preference.reset(), {});
  }
}
