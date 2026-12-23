import { TestBed } from '@angular/core/testing';
import { of, throwError } from 'rxjs';
import { describe, expect, it, vi } from 'vitest';
import { ApplicationsService } from '@core/services/applications.service';
import { KeywordReport } from '@core/contracts/keyword-report.model';
import { KeywordReportComponent } from './keyword-report.component';

const REPORT: KeywordReport = {
  tailored: true,
  cv_language: 'en',
  coverage: 0.5,
  present: [{ keyword: 'Python', mentions: 3 }],
  recoverable: [{ keyword: 'Docker', mentions: 1 }],
  missing: [{ keyword: 'Kafka', mentions: 2 }],
  warnings: [],
};

describe('KeywordReportComponent', () => {
  function mount(keywordReport = vi.fn(() => of(REPORT))) {
    TestBed.configureTestingModule({
      imports: [KeywordReportComponent],
      providers: [{ provide: ApplicationsService, useValue: { keywordReport } }],
    });
    const fixture = TestBed.createComponent(KeywordReportComponent);
    fixture.componentRef.setInput('applicationId', 'app-1');
    fixture.componentRef.setInput('language', 'en');
    fixture.detectChanges();
    fixture.detectChanges();
    return { fixture, el: fixture.nativeElement as HTMLElement, keywordReport };
  }

  it('separates skills to restore from skills the user does not have', () => {
    const { el } = mount();

    expect(el.querySelector('.coverage')?.textContent).toBe('50%');
    expect(el.querySelector('.recoverable')?.textContent).toContain('Docker');
    expect(el.querySelector('.missing')?.textContent).toContain('Kafka');
  });

  it('checks again when the language changes or the CV is re-tailored', () => {
    const { fixture, keywordReport } = mount();

    fixture.componentRef.setInput('language', 'es');
    fixture.detectChanges();
    fixture.componentRef.setInput('optimizationId', 'opt-2');
    fixture.detectChanges();

    expect(keywordReport.mock.calls).toEqual([
      ['app-1', 'en'],
      ['app-1', 'es'],
      ['app-1', 'es'],
    ]);
  });

  it('explains when there is no CV to check', () => {
    const { el } = mount(
      vi.fn(() => throwError(() => ({ error: { detail: 'Upload your CV first' } }))),
    );

    expect(el.textContent).toContain('Upload your CV first');
    expect(el.querySelector('.keywords')).toBeNull();
  });
});
