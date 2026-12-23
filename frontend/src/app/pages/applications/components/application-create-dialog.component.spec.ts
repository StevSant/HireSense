import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { of, throwError } from 'rxjs';
import { ApplicationsService } from '../../../core/services/applications.service';
import { PostingDraft } from '@core/contracts/posting-draft.model';
import { ApplicationCreateDialogComponent } from './application-create-dialog.component';

const DRAFT: PostingDraft = {
  url: 'https://jobs.example.com/1',
  title: 'Backend Engineer',
  company: 'Acme',
  description: 'Build APIs in Python',
  location: 'Quito',
  remote_modality: 'remote',
  salary_range: null,
  source: 'jobs.example.com',
  posted_date: '2026-12-01T00:00:00Z',
  existing_application_id: null,
};

describe('ApplicationCreateDialogComponent', () => {
  function mount(importFromUrl = vi.fn(() => of(DRAFT)), initialUrl = '') {
    const createManual = vi.fn(() => of({ id: 'app-1' }));
    TestBed.configureTestingModule({
      imports: [ApplicationCreateDialogComponent],
      providers: [
        provideRouter([]),
        { provide: ApplicationsService, useValue: { createManual, importFromUrl } },
      ],
    });
    const fixture = TestBed.createComponent(ApplicationCreateDialogComponent);
    fixture.componentRef.setInput('initialUrl', initialUrl);
    fixture.detectChanges();
    return { fixture, createManual, importFromUrl };
  }

  it('keeps optional listing metadata collapsed initially', () => {
    const { fixture } = mount();

    const details = fixture.nativeElement.querySelector('details.listing-metadata');
    expect(details).not.toBeNull();
    expect(details.open).toBe(false);
  });

  it('matches bounded API fields with input maxlength attributes', () => {
    const { fixture } = mount();
    const element: HTMLElement = fixture.nativeElement;

    expect(element.querySelector('#create-title')?.getAttribute('maxlength')).toBe('255');
    expect(element.querySelector('#create-company')?.getAttribute('maxlength')).toBe('255');
    expect(element.querySelector('#create-url')?.getAttribute('maxlength')).toBe('2048');
    expect(element.querySelector('#create-source')?.getAttribute('maxlength')).toBe('100');
  });

  it('submits salary text and optional listing metadata unchanged', () => {
    const { fixture, createManual } = mount();
    const component = fixture.componentInstance;
    component.title.set('  Backend Engineer  ');
    component.company.set('  Acme  ');
    component.description.set('Build APIs');
    component.location.set('Quito');
    component.remoteModality.set('on_site');
    component.salaryRange.set('USD 1,500-2,000/mo');
    component.source.set('Referral');
    component.postedDate.set('2026-07-01');

    component.submit();

    expect(createManual).toHaveBeenCalledWith({
      title: 'Backend Engineer',
      company: 'Acme',
      description: 'Build APIs',
      url: undefined,
      location: 'Quito',
      remote_modality: 'on_site',
      salary_range: 'USD 1,500-2,000/mo',
      source: 'Referral',
      posted_date: '2026-07-01T00:00:00Z',
    });
  });

  it('fills the form from a pasted link and creates nothing until submitted', () => {
    const { fixture, createManual, importFromUrl } = mount();
    const component = fixture.componentInstance;
    component.link.set(' https://jobs.example.com/1 ');

    component.fetchDetails();

    expect(importFromUrl).toHaveBeenCalledWith('https://jobs.example.com/1');
    expect(component.title()).toBe('Backend Engineer');
    expect(component.remoteModality()).toBe('remote');
    expect(component.postedDate()).toBe('2026-12-01');
    expect(createManual).not.toHaveBeenCalled();
  });

  it('reads the link it was opened with right away', () => {
    const { fixture, importFromUrl } = mount(undefined, 'https://jobs.example.com/1');

    expect(importFromUrl).toHaveBeenCalledTimes(1);
    expect(fixture.componentInstance.fetched()).toBe(true);
  });

  it('links to the existing application when the job is already tracked', () => {
    const { fixture } = mount(
      vi.fn(() => of({ ...DRAFT, existing_application_id: 'app-9' })),
      DRAFT.url,
    );
    fixture.detectChanges();

    const link = fixture.nativeElement.querySelector('.link-note a');
    expect(link.getAttribute('href')).toBe('/dashboard/applications/app-9');
  });

  it('keeps the link and explains when the page cannot be read', () => {
    const { fixture } = mount(
      vi.fn(() => throwError(() => ({ error: { detail: 'That site blocks automated reading' } }))),
      DRAFT.url,
    );
    const component = fixture.componentInstance;

    expect(component.linkError()).toBe('That site blocks automated reading');
    expect(component.url()).toBe(DRAFT.url);
    expect(component.fetching()).toBe(false);
  });

  it('offers a working bookmarklet rather than an "unsafe:" link', () => {
    const { fixture } = mount();
    const href = fixture.nativeElement.querySelector('.bookmarklet-link').getAttribute('href');

    expect(href.startsWith('javascript:')).toBe(true);
    expect(href).toContain('/dashboard/applications?add=');
  });
});
