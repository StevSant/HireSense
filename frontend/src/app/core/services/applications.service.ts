import { Injectable, inject } from '@angular/core';
import { HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';
import { ApiClient, API_ROUTES } from '@core/api';
import { Page } from '@core/contracts/page.model';
import { PagedResult } from '@core/contracts/paged-result.model';
import { fetchAllPages } from '../utils/fetch-all-pages';
import { ApplicationAggregate } from '@core/contracts/application-aggregate.model';
import { ApplicationListItem } from '@core/contracts/application-list-item.model';
import { ApplicationMatch } from '@core/contracts/application-match.model';
import { CvOptimization } from '@core/contracts/cv-optimization.model';
import { ApplicationInterviewPrep } from '@core/contracts/application-interview-prep.model';
import { GenerateCoverLetterPayload } from '@core/contracts/generate-cover-letter.model';
import { CoverLetter } from '@core/contracts/cover-letter.model';
import { CoverLetterLibraryItem } from '@core/contracts/cover-letter-library-item.model';
import { ApplicationPacket } from '@core/contracts/application-packet.model';
import { PostingDraft } from '@core/contracts/posting-draft.model';
import { KeywordReport } from '@core/contracts/keyword-report.model';

@Injectable({ providedIn: 'root' })
export class ApplicationsService {
  private api = inject(ApiClient);

  /** One page of applications, with the server's unfiltered total. */
  listPage(limit: number, offset: number): Observable<Page<ApplicationListItem>> {
    return this.api.get<Page<ApplicationListItem>>(API_ROUTES.applications.root(), {
      params: new HttpParams().set('limit', limit).set('offset', offset),
    });
  }

  /**
   * Every application, walked page by page.
   *
   * The screens that consume this (the list, the outreach picker, the interview
   * prep list) sort, filter and count client-side, so fetching only the default
   * first page silently dropped rows and made the status-tab badge counts wrong
   * once the user passed one page of applications.
   */
  listAll(): Observable<PagedResult<ApplicationListItem>> {
    return fetchAllPages((limit, offset) => this.listPage(limit, offset));
  }

  /** One page of the cross-application cover letter library. */
  listCoverLettersPage(limit: number, offset: number): Observable<Page<CoverLetterLibraryItem>> {
    return this.api.get<Page<CoverLetterLibraryItem>>(API_ROUTES.applications.coverLetters(), {
      params: new HttpParams().set('limit', limit).set('offset', offset),
    });
  }

  /** The whole cover letter library — the card sorts and searches it locally. */
  listAllCoverLetters(): Observable<PagedResult<CoverLetterLibraryItem>> {
    return fetchAllPages((limit, offset) => this.listCoverLettersPage(limit, offset));
  }

  get(id: string): Observable<ApplicationAggregate> {
    return this.api.get<ApplicationAggregate>(API_ROUTES.applications.byId({ id }));
  }

  getPacket(id: string): Observable<ApplicationPacket | null> {
    return this.api.get<ApplicationPacket | null>(API_ROUTES.applications.packet({ id }));
  }

  createPacket(id: string): Observable<ApplicationPacket> {
    return this.api.post<ApplicationPacket>(API_ROUTES.applications.packet({ id }), {});
  }

  approvePacket(id: string, packetId: string): Observable<ApplicationPacket> {
    return this.api.post<ApplicationPacket>(
      API_ROUTES.applications.packetApprove({ id, packetId }),
      {},
    );
  }

  revokePacket(id: string, packetId: string): Observable<ApplicationPacket> {
    return this.api.post<ApplicationPacket>(
      API_ROUTES.applications.packetRevoke({ id, packetId }),
      {},
    );
  }

  exportPacket(id: string): Observable<Blob> {
    return this.api.getBlob(API_ROUTES.applications.packetExport({ id }));
  }

  restorePacket(id: string, packet: ApplicationPacket): Observable<ApplicationPacket> {
    return this.api.post<ApplicationPacket>(API_ROUTES.applications.packetRestore({ id }), packet);
  }

  inspectQuality(id: string): Observable<Record<string, unknown>> {
    return this.api.get<Record<string, unknown>>(API_ROUTES.applications.quality({ id }));
  }

  createFromJob(jobId: string): Observable<ApplicationAggregate> {
    return this.api.post<ApplicationAggregate>(API_ROUTES.applications.root(), { job_id: jobId });
  }

  createManual(payload: {
    title: string;
    company: string;
    description: string;
    url?: string;
    notes?: string;
    location?: string;
    remote_modality?: 'remote' | 'hybrid' | 'on_site';
    salary_range?: string;
    source?: string;
    posted_date?: string;
  }): Observable<ApplicationAggregate> {
    return this.api.post<ApplicationAggregate>(API_ROUTES.applications.root(), payload);
  }

  /** Read a posting's page and return its fields for review. Saves nothing. */
  importFromUrl(url: string): Observable<PostingDraft> {
    return this.api.post<PostingDraft>(API_ROUTES.applications.importUrl(), { url });
  }

  keywordReport(id: string, language: 'en' | 'es'): Observable<KeywordReport> {
    return this.api.get<KeywordReport>(API_ROUTES.applications.keywordReport({ id }), {
      params: new HttpParams().set('language', language),
    });
  }

  remove(id: string): Observable<void> {
    return this.api.delete<void>(API_ROUTES.applications.byId({ id }), {
      params: new HttpParams().set('confirm', 'true'),
    });
  }

  updateSnapshot(
    id: string,
    payload: { description?: string; required_skills?: string[] },
  ): Observable<ApplicationAggregate> {
    return this.api.put<ApplicationAggregate>(API_ROUTES.applications.jobSnapshot({ id }), payload);
  }

  regenerateSkills(id: string): Observable<ApplicationAggregate> {
    return this.api.post<ApplicationAggregate>(
      API_ROUTES.applications.regenerateSkills({ id }),
      {},
    );
  }

  generateMatch(id: string, cvLanguage: string): Observable<ApplicationMatch> {
    return this.api.post<ApplicationMatch>(API_ROUTES.applications.match({ id }), {
      cv_language: cvLanguage,
    });
  }

  generateOptimization(
    id: string,
    payload: { cv_language: string; match_id?: string },
  ): Observable<CvOptimization> {
    return this.api.post<CvOptimization>(API_ROUTES.applications.optimize({ id }), payload);
  }

  generateInterviewPrep(id: string): Observable<ApplicationInterviewPrep> {
    return this.api.post<ApplicationInterviewPrep>(
      API_ROUTES.applications.interviewPrep({ id }),
      {},
    );
  }

  generateCoverLetter(id: string, payload: GenerateCoverLetterPayload): Observable<CoverLetter> {
    return this.api.post<CoverLetter>(API_ROUTES.applications.coverLetter({ id }), payload);
  }

  downloadCvPdf(id: string): Observable<Blob> {
    return this.api.getBlob(API_ROUTES.applications.cvPdf({ id }));
  }

  /**
   * Fetch a CV PDF as a blob for inline preview. `original: true` compiles the
   * untouched profile CV in `language`; otherwise the latest optimized CV.
   */
  fetchCvPdf(
    id: string,
    opts: { original?: boolean; language?: 'en' | 'es' } = {},
  ): Observable<Blob> {
    let params = new HttpParams();
    if (opts.original) params = params.set('original', 'true');
    if (opts.language) params = params.set('language', opts.language);
    return this.api.getBlob(API_ROUTES.applications.cvPdf({ id }), { params });
  }

  /** Compile the user's untouched profile CV (no optimization required). */
  downloadOriginalCvPdf(id: string, language: 'en' | 'es' = 'en'): Observable<Blob> {
    const params = new HttpParams().set('original', 'true').set('language', language);
    return this.api.getBlob(API_ROUTES.applications.cvPdf({ id }), { params });
  }

  downloadCoverLetterPdf(id: string): Observable<Blob> {
    return this.api.getBlob(API_ROUTES.applications.coverLetterPdf({ id }));
  }

  downloadBundle(id: string): Observable<Blob> {
    return this.api.getBlob(API_ROUTES.applications.bundleZip({ id }));
  }

  markApplied(id: string): Observable<ApplicationAggregate> {
    return this.api.post<ApplicationAggregate>(API_ROUTES.applications.markApplied({ id }), {});
  }
}
