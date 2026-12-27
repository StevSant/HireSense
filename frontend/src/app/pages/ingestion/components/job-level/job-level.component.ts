import { Component, computed, input } from '@angular/core';
import { NormalizedJob } from '@core/contracts/normalized-job.model';
import { SeniorityLevel } from '@core/contracts/seniority-level.model';

const LEVEL_LABELS: Partial<Record<SeniorityLevel, string>> = {
  intern: 'Intern',
  junior: 'Junior',
  mid: 'Mid',
  senior: 'Senior',
  lead: 'Lead+',
};

/** The level a role is for, coloured by how far it is above the candidate's. */
@Component({
  selector: 'app-job-level',
  standalone: true,
  templateUrl: './job-level.component.html',
  styleUrl: './job-level.component.scss',
})
export class JobLevelComponent {
  job = input.required<NormalizedJob>();

  label = computed(() => {
    const level = this.job().role_level;
    return (level && LEVEL_LABELS[level]) || null;
  });

  fit = computed<'unknown' | 'match' | 'stretch' | 'far'>(() => {
    const gap = this.job().levels_above_candidate ?? null;
    if (gap === null) return 'unknown';
    if (gap === 0) return 'match';
    return gap === 1 ? 'stretch' : 'far';
  });

  explanation = computed(() => {
    switch (this.fit()) {
      case 'match':
        return 'Within your level';
      case 'stretch':
        return 'One level above yours';
      case 'far':
        return `${this.job().levels_above_candidate} levels above yours`;
      default:
        return this.label()
          ? 'Set your career level in your profile to compare'
          : 'The posting does not state a level';
    }
  });
}
