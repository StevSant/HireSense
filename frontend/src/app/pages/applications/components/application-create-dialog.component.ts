import { Component, DestroyRef, OnInit, inject, input, output, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { HttpErrorResponse } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { DomSanitizer } from '@angular/platform-browser';
import { RouterLink } from '@angular/router';
import { ApplicationsService } from '../../../core/services/applications.service';
import { PostingDraft } from '@core/contracts/posting-draft.model';
import { buildBookmarklet } from '../lib/bookmarklet';

@Component({
  selector: 'app-application-create-dialog',
  standalone: true,
  imports: [FormsModule, RouterLink],
  templateUrl: './application-create-dialog.component.html',
  styleUrl: './application-create-dialog.component.scss',
})
export class ApplicationCreateDialogComponent implements OnInit {
  private service = inject(ApplicationsService);
  private readonly destroyRef = inject(DestroyRef);

  /** A posting link to read straight away (the bookmarklet's `?add=` value). */
  initialUrl = input('');

  closed = output<void>();
  created = output<string>();

  title = signal('');
  company = signal('');
  description = signal('');
  url = signal('');
  location = signal('');
  remoteModality = signal<'remote' | 'hybrid' | 'on_site' | ''>('');
  salaryRange = signal('');
  source = signal('');
  postedDate = signal('');
  saving = signal(false);
  error = signal('');

  link = signal('');
  fetching = signal(false);
  linkError = signal('');
  /** Set once a page was read, so the user knows to check what we found. */
  fetched = signal(false);
  existingApplicationId = signal<string | null>(null);

  // Safe to bypass: built only from our own origin and a constant script, with
  // no user or job data in it. Angular strips `javascript:` links otherwise.
  readonly bookmarklet = inject(DomSanitizer).bypassSecurityTrustUrl(
    buildBookmarklet(window.location.origin),
  );

  ngOnInit(): void {
    const url = this.initialUrl().trim();
    if (!url) return;
    this.link.set(url);
    this.fetchDetails();
  }

  /** Fill the form from the posting's own page; the user reviews before saving. */
  fetchDetails(): void {
    const url = this.link().trim();
    if (!url || this.fetching()) return;
    this.fetching.set(true);
    this.linkError.set('');
    this.fetched.set(false);
    this.existingApplicationId.set(null);
    this.service
      .importFromUrl(url)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (draft) => {
          this.applyDraft(draft);
          this.fetching.set(false);
          this.fetched.set(true);
        },
        error: (err: HttpErrorResponse) => {
          const detail: unknown = err?.error?.detail;
          this.linkError.set(
            typeof detail === 'string'
              ? detail
              : 'Could not read that page. Paste the details below.',
          );
          // Keep the link so pasting the rest by hand still records it.
          this.url.set(url);
          this.fetching.set(false);
        },
      });
  }

  private applyDraft(draft: PostingDraft): void {
    this.url.set(draft.url);
    this.title.set(draft.title);
    this.company.set(draft.company);
    this.description.set(draft.description);
    this.location.set(draft.location ?? '');
    this.remoteModality.set(draft.remote_modality ?? '');
    this.salaryRange.set(draft.salary_range ?? '');
    this.source.set(draft.source ?? '');
    this.postedDate.set(draft.posted_date?.slice(0, 10) ?? '');
    this.existingApplicationId.set(draft.existing_application_id);
  }

  submit(): void {
    const t = this.title().trim();
    const c = this.company().trim();
    const d = this.description().trim();
    if (!t || !c || !d) {
      this.error.set('Title, company, and description are required');
      return;
    }
    this.saving.set(true);
    this.error.set('');
    this.service
      .createManual({
        title: t,
        company: c,
        description: d,
        url: this.url().trim() || undefined,
        location: this.location().trim() || undefined,
        remote_modality: this.remoteModality() || undefined,
        salary_range: this.salaryRange().trim() || undefined,
        source: this.source().trim() || undefined,
        posted_date: this.postedDate() ? `${this.postedDate()}T00:00:00Z` : undefined,
      })
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (agg) => {
          this.saving.set(false);
          this.created.emit(agg.id);
        },
        error: (err) => {
          this.error.set(err?.error?.detail ?? 'Create failed');
          this.saving.set(false);
        },
      });
  }

  onOverlay(ev: MouseEvent): void {
    if ((ev.target as HTMLElement).classList.contains('overlay')) {
      this.closed.emit();
    }
  }

  /** Dismiss the dialog with the Escape key for keyboard accessibility. */
  onEscape(): void {
    this.closed.emit();
  }
}
