import { Injectable } from '@angular/core';
import { HttpParams } from '@angular/common/http';
import { Observable, map } from 'rxjs';
import { ApiClient, API_ROUTES } from '@core/api';
import { InterviewPrep } from '@core/contracts/interview-prep.model';
import { PitchAnswerFeedback } from '@core/contracts/pitch-answer-feedback.model';
import { PitchAnswerRequest } from '@core/contracts/pitch-answer-request.model';
import { PitchReview } from '@core/contracts/pitch-review.model';
import { PitchReviewRequest } from '@core/contracts/pitch-review-request.model';
import { PrepareRequest } from '@core/contracts/prepare-request.model';
import { Story } from '@core/contracts/story.model';
import { Page } from '@core/contracts/page.model';
import { fetchAllPages } from '../utils/fetch-all-pages';

@Injectable({ providedIn: 'root' })
export class InterviewService {
  constructor(private api: ApiClient) {}

  /** One page of STAR stories with the server total. */
  listStoriesPage(limit: number, offset: number): Observable<Page<Story>> {
    return this.api.get<Page<Story>>(API_ROUTES.interview.stories(), {
      params: new HttpParams().set('limit', limit).set('offset', offset),
    });
  }

  /** Every story, walked page by page — the story bank filters them locally. */
  listStories(): Observable<Story[]> {
    return fetchAllPages((limit, offset) => this.listStoriesPage(limit, offset)).pipe(
      map((page) => page.items),
    );
  }

  createStory(body: Record<string, string>): Observable<Story> {
    return this.api.post<Story>(API_ROUTES.interview.stories(), body);
  }

  deleteStory(id: string): Observable<void> {
    return this.api.delete<void>(API_ROUTES.interview.story({ id }));
  }

  prepare(request: PrepareRequest): Observable<InterviewPrep> {
    return this.api.post<InterviewPrep>(API_ROUTES.interview.prepare(), request);
  }

  reviewPitch(request: PitchReviewRequest): Observable<PitchReview> {
    return this.api.post<PitchReview>(API_ROUTES.interview.pitchReview(), request);
  }

  reviewPitchAnswer(request: PitchAnswerRequest): Observable<PitchAnswerFeedback> {
    return this.api.post<PitchAnswerFeedback>(API_ROUTES.interview.pitchAnswer(), request);
  }
}
