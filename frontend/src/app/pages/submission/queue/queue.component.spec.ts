import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { QueueComponent } from './queue.component';

const ESCALATED = {
  id: 'att-1',
  application_id: 'app-1',
  job_id: 'greenhouse:123',
  packet_id: 'pk-1',
  channel: 'greenhouse',
  target_url: 'https://boards.greenhouse.io/acme/jobs/1',
  status: 'escalated',
  attempt_no: 1,
  escalation_reason: 'Needs a human answer: Desired salary',
  escalated_fields: ['Desired salary'],
  evidence: {},
  created_at: null,
  finished_at: null,
};

describe('QueueComponent', () => {
  let httpMock: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [QueueComponent],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    httpMock = TestBed.inject(HttpTestingController);
  });
  afterEach(() => httpMock.verify());

  function createAndLoad(rows: unknown[] = [ESCALATED]) {
    const fixture = TestBed.createComponent(QueueComponent);
    fixture.detectChanges();
    httpMock.expectOne('/api/submission/attempts?limit=50&status=escalated').flush(rows);
    fixture.detectChanges();
    return fixture;
  }

  it('loads only escalated attempts on init', () => {
    const fixture = createAndLoad();
    expect(fixture.componentInstance.attempts().length).toBe(1);
    expect(fixture.componentInstance.attempts()[0].job_id).toBe('greenhouse:123');
  });

  it('renders the escalation reason', () => {
    const fixture = createAndLoad();
    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('Desired salary');
  });

  it('shows an empty state when nothing is waiting', () => {
    const fixture = createAndLoad([]);
    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('Nothing waiting');
  });

  it('blocks resume until every escalated field is answered', () => {
    const fixture = createAndLoad();
    const component = fixture.componentInstance;
    expect(component.canResume(component.attempts()[0])).toBe(false);
    component.setAnswer('att-1', 'Desired salary', '70000 EUR');
    expect(component.canResume(component.attempts()[0])).toBe(true);
  });

  it('treats a whitespace-only answer as unanswered', () => {
    const fixture = createAndLoad();
    const component = fixture.componentInstance;
    component.setAnswer('att-1', 'Desired salary', '   ');
    expect(component.canResume(component.attempts()[0])).toBe(false);
  });

  it('posts the entered answers when resuming and reloads', () => {
    const fixture = createAndLoad();
    const component = fixture.componentInstance;
    component.setAnswer('att-1', 'Desired salary', '70000 EUR');
    component.resume(component.attempts()[0]);

    const req = httpMock.expectOne('/api/submission/attempts/att-1/resume');
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ answers: { 'Desired salary': '70000 EUR' } });
    req.flush({ ...ESCALATED, status: 'queued' });

    httpMock.expectOne('/api/submission/attempts?limit=50&status=escalated').flush([]);
    expect(component.notice()).toContain('will not be asked again');
  });

  it('offers the draft for editing and keeps an edit across a refresh', () => {
    const row = { ...ESCALATED, evidence: { drafts: { 'Desired salary': 'Draft' } } };
    const fixture = createAndLoad([row]);
    const component = fixture.componentInstance;
    component.toggle('att-1');
    fixture.detectChanges();
    expect(component.answerFor('att-1', 'Desired salary')).toBe('Draft');
    expect(fixture.nativeElement.textContent).toContain('Drafted by the agent');

    component.setAnswer('att-1', 'Desired salary', 'Mine');
    component.load();
    httpMock.expectOne('/api/submission/attempts?limit=50&status=escalated').flush([row]);
    expect(component.answerFor('att-1', 'Desired salary')).toBe('Mine');
  });

  it('offers exactly the options of a dropdown question', () => {
    const fixture = createAndLoad([
      { ...ESCALATED, evidence: { options: { 'Desired salary': ['Yes', 'No'] } } },
    ]);
    fixture.componentInstance.toggle('att-1');
    fixture.detectChanges();
    const options = (fixture.nativeElement as HTMLElement).querySelectorAll('select option');
    expect(Array.from(options, (o) => o.textContent?.trim())).toEqual([
      'Choose an option',
      'Yes',
      'No',
    ]);
  });

  it('abandons an attempt and reloads', () => {
    const fixture = createAndLoad();
    const component = fixture.componentInstance;
    component.abandon(component.attempts()[0]);

    const req = httpMock.expectOne('/api/submission/attempts/att-1/abandon');
    expect(req.request.method).toBe('POST');
    req.flush({ ...ESCALATED, status: 'abandoned' });

    httpMock.expectOne('/api/submission/attempts?limit=50&status=escalated').flush([]);
    expect(component.notice()).toContain('abandoned');
  });

  it('surfaces a load failure', () => {
    const fixture = TestBed.createComponent(QueueComponent);
    fixture.detectChanges();
    httpMock
      .expectOne('/api/submission/attempts?limit=50&status=escalated')
      .flush({ detail: 'boom' }, { status: 500, statusText: 'Server Error' });
    expect(fixture.componentInstance.error()).toBe('boom');
  });

  it('shows the unlabelled-fields placeholder without its prefix and requires a note', () => {
    const placeholder = '[Unlabelled form fields] The agent could not fill some fields.';
    const fixture = createAndLoad([{ ...ESCALATED, escalated_fields: [placeholder] }]);
    const component = fixture.componentInstance;
    component.toggle('att-1');
    fixture.detectChanges();

    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('The agent could not fill some fields.');
    expect(text).not.toContain('[Unlabelled form fields]');
    expect(component.canResume(component.attempts()[0])).toBe(false);

    component.setAnswer('att-1', placeholder, 'They are optional');
    component.resume(component.attempts()[0]);
    httpMock.expectOne('/api/submission/attempts/att-1/resume').flush({});
    httpMock.expectOne('/api/submission/attempts?limit=50&status=escalated').flush([]);
    // The placeholder reply is not a profile answer, so the notice does not claim it was saved.
    expect(component.notice()).toBe('Queued for another attempt.');
  });

  it('surfaces a 409 refusal from resume', () => {
    const fixture = createAndLoad();
    const component = fixture.componentInstance;
    component.setAnswer('att-1', 'Desired salary', '70000 EUR');
    component.resume(component.attempts()[0]);
    httpMock
      .expectOne('/api/submission/attempts/att-1/resume')
      .flush(
        { detail: 'This application is queued, not waiting for review' },
        { status: 409, statusText: 'Conflict' },
      );
    expect(component.error()).toContain('not waiting for review');
  });

  it('does not claim nothing was sent for a post-click escalation', () => {
    const fixture = createAndLoad([
      { ...ESCALATED, id: 'att-2', escalated_fields: [], evidence: { submit_clicked: true } },
      { ...ESCALATED, id: 'att-3', escalated_fields: [], evidence: { submit_intent_at: 'x' } },
      ESCALATED,
    ]);
    const component = fixture.componentInstance;
    const [clicked, checkpointed, paused] = component.attempts();
    expect(component.mayHaveBeenSubmitted(clicked)).toBe(true);
    expect(component.mayHaveBeenSubmitted(checkpointed)).toBe(true);
    expect(component.mayHaveBeenSubmitted(paused)).toBe(false);

    const root = fixture.nativeElement as HTMLElement;
    expect(root.querySelectorAll('.attempt__badge').length).toBe(2);
    const text = root.textContent ?? '';
    expect(text).not.toContain('Nothing is submitted until you answer');
    expect(text).toContain("check the employer's site");
  });

  it('toggles a row open and closed', () => {
    const fixture = createAndLoad();
    const component = fixture.componentInstance;
    component.toggle('att-1');
    expect(component.expandedId()).toBe('att-1');
    component.toggle('att-1');
    expect(component.expandedId()).toBeNull();
  });
});
