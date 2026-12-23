import { Injectable, inject } from '@angular/core';
import { HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';
import { ApiClient, API_ROUTES } from '@core/api';
import { Agenda } from '@core/contracts/agenda.model';
import { AgendaItemKind } from '@core/contracts/agenda-item-kind.model';
import { InterviewOutcome } from '@core/contracts/interview-outcome.model';
import { InterviewRound } from '@core/contracts/interview-round.model';
import { ScheduleInterviewRequest } from '@core/contracts/schedule-interview-request.model';

@Injectable({ providedIn: 'root' })
export class AgendaService {
  private api = inject(ApiClient);

  today(): Observable<Agenda> {
    return this.api.get<Agenda>(API_ROUTES.agenda.root());
  }

  snooze(applicationId: string, kind: AgendaItemKind, days: number): Observable<void> {
    return this.api.post<void>(API_ROUTES.agenda.snooze(), {
      application_id: applicationId,
      kind,
      days,
    });
  }

  listInterviews(applicationId: string): Observable<InterviewRound[]> {
    return this.api.get<InterviewRound[]>(API_ROUTES.agenda.interviews(), {
      params: new HttpParams().set('application_id', applicationId),
    });
  }

  scheduleInterview(request: ScheduleInterviewRequest): Observable<InterviewRound> {
    return this.api.post<InterviewRound>(API_ROUTES.agenda.interviews(), request);
  }

  setInterviewOutcome(id: string, outcome: InterviewOutcome): Observable<InterviewRound> {
    return this.api.patch<InterviewRound>(API_ROUTES.agenda.interview({ id }), { outcome });
  }

  deleteInterview(id: string): Observable<void> {
    return this.api.delete<void>(API_ROUTES.agenda.interview({ id }));
  }

  /** One interview as an .ics file, or every scheduled one when no id is given. */
  downloadCalendar(id?: string): Observable<Blob> {
    return this.api.getBlob(
      id ? API_ROUTES.agenda.interviewCalendar({ id }) : API_ROUTES.agenda.calendar(),
    );
  }
}
