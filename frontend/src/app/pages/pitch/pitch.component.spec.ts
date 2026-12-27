import { TestBed } from '@angular/core/testing';
import { Subject, of, throwError } from 'rxjs';
import { PitchReview } from '@core/contracts/pitch-review.model';
import { InterviewService } from '../../core/services/interview.service';
import { PitchComponent } from './pitch.component';

const TRANSCRIPT = 'Job boards bury good matches, so I built a tool that ranks them for me.';

const REVIEW: PitchReview = {
  word_count: 500,
  estimated_seconds: 200,
  target_seconds: 180,
  first_impression: 'Strong start.',
  strengths: [],
  issues: [{ quote: 'bury good matches', problem: 'Vague', fix: 'Show one' }],
  missing: [],
  suggested_script: 'Script',
  likely_questions: ['What broke first?'],
};

describe('PitchComponent', () => {
  const service = { reviewPitch: vi.fn(), reviewPitchAnswer: vi.fn() };

  function mount() {
    TestBed.configureTestingModule({
      imports: [PitchComponent],
      providers: [{ provide: InterviewService, useValue: service }],
    });
    const fixture = TestBed.createComponent(PitchComponent);
    fixture.detectChanges();
    return { fixture, component: fixture.componentInstance };
  }

  beforeEach(() => {
    service.reviewPitch.mockReset().mockReturnValue(of(REVIEW));
    service.reviewPitchAnswer.mockReset();
  });

  it('does not send a transcript too short to judge', () => {
    const { component } = mount();
    component.transcript.set('hi');

    component.runReview();

    expect(service.reviewPitch).not.toHaveBeenCalled();
  });

  it('shows the review and how far over the target it runs', () => {
    const { fixture, component } = mount();
    component.transcript.set(TRANSCRIPT);

    component.runReview();
    fixture.detectChanges();

    expect(service.reviewPitch).toHaveBeenCalledWith({
      transcript: TRANSCRIPT,
      target_seconds: 180,
    });
    const text = (fixture.nativeElement as HTMLElement).textContent;
    expect(text).toContain('Strong start.');
    expect(text).toContain('0:20 over your target');
  });

  it('ignores a second submit while a review is running', () => {
    service.reviewPitch.mockReturnValue(new Subject());
    const { component } = mount();
    component.transcript.set(TRANSCRIPT);

    component.runReview();
    component.runReview();

    expect(service.reviewPitch).toHaveBeenCalledTimes(1);
  });

  it('shows the server message when a review fails', () => {
    service.reviewPitch.mockReturnValue(
      throwError(() => ({ status: 502, error: { detail: 'Try again.' } })),
    );
    const { fixture, component } = mount();
    component.transcript.set(TRANSCRIPT);

    component.runReview();
    fixture.detectChanges();

    expect(fixture.nativeElement.querySelector('[role="alert"]').textContent).toBe('Try again.');
  });

  it('keeps late feedback under the question it answers', () => {
    const reply = new Subject();
    service.reviewPitchAnswer.mockReturnValue(reply);
    const { component } = mount();
    component.practise('First?');
    component.answer.set('Because.');
    component.runAnswer();

    component.practise('Second?');
    reply.next({ verdict: 'About first', what_worked: [], what_to_change: [] });

    expect(component.feedback()).toBeNull();
  });

  it('moves on to the follow-up question with an empty answer', () => {
    service.reviewPitchAnswer.mockReturnValue(
      of({ verdict: 'Clear', what_worked: [], what_to_change: [], follow_up_question: 'Why?' }),
    );
    const { component } = mount();
    component.practise('What broke first?');
    component.answer.set('The ranking.');

    component.runAnswer();
    component.practise(component.feedback()!.follow_up_question);

    expect(component.question()).toBe('Why?');
    expect(component.answer()).toBe('');
    expect(component.feedback()).toBeNull();
  });
});
