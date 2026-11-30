import { Injectable, inject } from '@angular/core';
import { HttpParams } from '@angular/common/http';
import { Observable, map } from 'rxjs';
import { ApiClient, API_ROUTES } from '@core/api';
import { InboxSignal } from '@core/contracts/inbox-signal.model';
import { Page } from '@core/contracts/page.model';
import { fetchAllPages } from '../utils/fetch-all-pages';

@Injectable({ providedIn: 'root' })
export class InboxSignalsService {
  private readonly api = inject(ApiClient);

  /** One page of pending signals with the server total. */
  listPendingPage(limit: number, offset: number): Observable<Page<InboxSignal>> {
    return this.api.get<Page<InboxSignal>>(API_ROUTES.inbox.signals(), {
      params: new HttpParams().set('state', 'pending').set('limit', limit).set('offset', offset),
    });
  }

  /** Every pending signal, walked page by page (the review list shows them all). */
  listPending(): Observable<InboxSignal[]> {
    return fetchAllPages((limit, offset) => this.listPendingPage(limit, offset)).pipe(
      map((page) => page.items),
    );
  }

  confirm(id: string): Observable<InboxSignal> {
    return this.api.post<InboxSignal>(API_ROUTES.inbox.confirmSignal({ id }), {});
  }

  dismiss(id: string): Observable<InboxSignal> {
    return this.api.post<InboxSignal>(API_ROUTES.inbox.dismissSignal({ id }), {});
  }
}
