import { Component, DestroyRef, effect, inject, input, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { HttpErrorResponse } from '@angular/common/http';
import { KeywordReport } from '@core/contracts/keyword-report.model';
import { ApplicationsService } from '@core/services/applications.service';

/** Which of the posting's keywords the CV about to be sent actually contains. */
@Component({
  selector: 'app-keyword-report',
  standalone: true,
  templateUrl: './keyword-report.component.html',
  styleUrl: './keyword-report.component.scss',
})
export class KeywordReportComponent {
  private service = inject(ApplicationsService);
  private readonly destroyRef = inject(DestroyRef);
  private requestSeq = 0;

  applicationId = input.required<string>();
  language = input.required<'en' | 'es'>();
  /** Changes when the CV is re-tailored, which makes the last report stale. */
  optimizationId = input<string | null>(null);

  report = signal<KeywordReport | null>(null);
  error = signal('');

  constructor() {
    effect(() => {
      this.optimizationId();
      this.load(this.applicationId(), this.language());
    });
  }

  private load(id: string, language: 'en' | 'es'): void {
    const seq = ++this.requestSeq;
    this.error.set('');
    this.service
      .keywordReport(id, language)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (report) => {
          if (seq === this.requestSeq) this.report.set(report);
        },
        error: (err: HttpErrorResponse) => {
          if (seq !== this.requestSeq) return;
          const detail: unknown = err?.error?.detail;
          this.report.set(null);
          this.error.set(typeof detail === 'string' ? detail : 'Could not check the keywords');
        },
      });
  }
}
