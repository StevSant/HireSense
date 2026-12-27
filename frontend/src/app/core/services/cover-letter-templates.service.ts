import { Injectable, inject } from '@angular/core';
import { HttpParams } from '@angular/common/http';
import { Observable, map } from 'rxjs';
import { ApiClient, API_ROUTES } from '@core/api';
import { CoverLetterTemplate } from '@core/contracts/cover-letter-template.model';
import { ImportedLetter } from '@core/contracts/imported-letter.model';
import { Page } from '@core/contracts/page.model';
import { CoverLetterTemplateUpsert } from '@core/contracts/cover-letter-template-upsert.model';
import { fetchAllPages } from '../utils/fetch-all-pages';

@Injectable({ providedIn: 'root' })
export class CoverLetterTemplatesService {
  private api = inject(ApiClient);

  /** One page of templates with the server total. */
  listPage(limit: number, offset: number): Observable<Page<CoverLetterTemplate>> {
    return this.api.get<Page<CoverLetterTemplate>>(API_ROUTES.coverLetterTemplates.root(), {
      params: new HttpParams().set('limit', limit).set('offset', offset),
    });
  }

  /** Every template, walked page by page — pickers sort and search them locally. */
  list(): Observable<CoverLetterTemplate[]> {
    return fetchAllPages((limit, offset) => this.listPage(limit, offset)).pipe(
      map((page) => page.items),
    );
  }

  /** Reads a letter file into form fields. Nothing is saved. */
  importFile(file: File): Observable<ImportedLetter> {
    const form = new FormData();
    form.append('file', file);
    return this.api.post<ImportedLetter>(API_ROUTES.coverLetterTemplates.importFile(), form);
  }

  create(payload: CoverLetterTemplateUpsert): Observable<CoverLetterTemplate> {
    return this.api.post<CoverLetterTemplate>(API_ROUTES.coverLetterTemplates.root(), payload);
  }

  update(id: string, payload: CoverLetterTemplateUpsert): Observable<CoverLetterTemplate> {
    return this.api.patch<CoverLetterTemplate>(
      API_ROUTES.coverLetterTemplates.byId({ id }),
      payload,
    );
  }

  remove(id: string): Observable<void> {
    return this.api.delete<void>(API_ROUTES.coverLetterTemplates.byId({ id }));
  }
}
