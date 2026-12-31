import { TestBed } from '@angular/core/testing';
import { NormalizedJob } from '@core/contracts/normalized-job.model';
import { JobLevelComponent } from './job-level.component';

function render(job: Partial<NormalizedJob>): HTMLElement {
  const fixture = TestBed.createComponent(JobLevelComponent);
  fixture.componentRef.setInput('job', job);
  fixture.detectChanges();
  return fixture.nativeElement;
}

describe('JobLevelComponent', () => {
  it.each([
    [0, 'level-match'],
    [1, 'level-stretch'],
    [2, 'level-far'],
    [null, 'level-unknown'],
  ])('colours a gap of %s', (gap, cssClass) => {
    const element = render({ role_level: 'mid', levels_above_candidate: gap });

    expect(element.querySelector('.level')!.textContent).toBe('Mid');
    expect(element.querySelector('.level')!.classList).toContain(cssClass);
  });

  it('shows the years asked for only when stated', () => {
    expect(render({ min_years_experience: 3 }).textContent).toContain('3+ years');
    expect(render({}).querySelector('.years')).toBeNull();
  });

  it('shows a dash when the posting states no level', () => {
    expect(render({ role_level: null }).querySelector('.level')!.textContent).toBe('—');
  });
});
