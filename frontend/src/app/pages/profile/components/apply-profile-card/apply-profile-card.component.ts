import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  effect,
  inject,
  input,
  signal,
  untracked,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { finalize } from 'rxjs';
import { ApplyProfile } from '@core/contracts/apply-profile.model';
import { CandidateProfile } from '@core/contracts/candidate-profile.model';
import { ScreeningAnswer } from '@core/contracts/screening-answer.model';
import { ProfileService } from '../../../../core/services/profile.service';
import { environment } from '../../../../../environments/environment';

type TriState = '' | 'yes' | 'no';
type WorkAuthorizationStatus = 'authorized' | 'requires_sponsorship' | 'unknown';

type CareerLevel = NonNullable<ApplyProfile['career_level']>;

interface ApplyProfileFormState {
  first_name: string;
  last_name: string;
  preferred_name: string;
  work_authorization: string;
  work_authorization_status: WorkAuthorizationStatus;
  desired_salary: string;
  years_of_experience: string;
  career_level: CareerLevel | '';
  expected_graduation: string;
  willing_to_relocate: TriState;
  start_availability: string;
  screening_answers: ScreeningAnswer[];
}

function triFromBool(value: boolean | null | undefined): TriState {
  if (value === true) return 'yes';
  if (value === false) return 'no';
  return '';
}

function boolFromTri(value: TriState): boolean | null {
  if (value === 'yes') return true;
  if (value === 'no') return false;
  return null;
}

function authorizationStatus(profile: ApplyProfile | null): WorkAuthorizationStatus {
  if (profile?.work_authorization_status) return profile.work_authorization_status;
  if (profile?.requires_visa_sponsorship === true) return 'requires_sponsorship';
  if (profile?.requires_visa_sponsorship === false) return 'authorized';
  return 'unknown';
}

function sponsorshipRequirement(status: WorkAuthorizationStatus): boolean | null {
  if (status === 'requires_sponsorship') return true;
  if (status === 'authorized') return false;
  return null;
}

function snapshot(profile: CandidateProfile): ApplyProfileFormState {
  const ap = profile.apply_profile ?? null;
  return {
    first_name: ap?.first_name ?? '',
    last_name: ap?.last_name ?? '',
    preferred_name: ap?.preferred_name ?? '',
    work_authorization: ap?.work_authorization ?? '',
    work_authorization_status: authorizationStatus(ap),
    desired_salary: ap?.desired_salary ?? '',
    years_of_experience: ap?.years_of_experience != null ? String(ap.years_of_experience) : '',
    career_level: ap?.career_level ?? '',
    expected_graduation: ap?.expected_graduation ?? '',
    willing_to_relocate: triFromBool(ap?.willing_to_relocate),
    start_availability: ap?.start_availability ?? '',
    screening_answers: (ap?.screening_answers ?? []).map((a) => ({ ...a })),
  };
}

@Component({
  selector: 'app-apply-profile-card',
  standalone: true,
  imports: [FormsModule],
  templateUrl: './apply-profile-card.component.html',
  styleUrl: './apply-profile-card.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ApplyProfileCardComponent {
  private profileService = inject(ProfileService);
  private readonly destroyRef = inject(DestroyRef);

  profile = input.required<CandidateProfile>();

  form = signal<ApplyProfileFormState>(this.empty());
  baseline = signal<ApplyProfileFormState>(this.empty());
  saving = signal(false);
  error = signal('');
  savedFlash = signal(false);

  constructor() {
    effect(() => {
      const snap = snapshot(this.profile());
      // Re-syncing while the user is mid-edit would wipe their answers *and*
      // reset baseline, making isDirty() false so save() early-returns and the
      // form silently never persists. Background refetches mint new profile
      // identities routinely, so hold the local edits until they are saved.
      // untracked(): reading form/baseline here must not make this effect
      // re-run on every keystroke.
      if (untracked(() => this.isDirty())) return;
      this.form.set(snap);
      this.baseline.set(snap);
    });
  }

  private empty(): ApplyProfileFormState {
    return {
      first_name: '',
      last_name: '',
      preferred_name: '',
      work_authorization: '',
      work_authorization_status: 'unknown',
      desired_salary: '',
      years_of_experience: '',
      career_level: '',
      expected_graduation: '',
      willing_to_relocate: '',
      start_availability: '',
      screening_answers: [],
    };
  }

  set<K extends keyof ApplyProfileFormState>(key: K, value: ApplyProfileFormState[K]): void {
    this.form.update((current) => ({ ...current, [key]: value }));
  }

  addScreeningAnswer(): void {
    this.form.update((current) => ({
      ...current,
      screening_answers: [...current.screening_answers, { question: '', answer: '' }],
    }));
  }

  updateScreeningAnswer(index: number, field: keyof ScreeningAnswer, value: string): void {
    this.form.update((current) => ({
      ...current,
      screening_answers: current.screening_answers.map((a, i) =>
        i === index ? { ...a, [field]: value } : a,
      ),
    }));
  }

  removeScreeningAnswer(index: number): void {
    this.form.update((current) => ({
      ...current,
      screening_answers: current.screening_answers.filter((_, i) => i !== index),
    }));
  }

  isDirty(): boolean {
    return JSON.stringify(this.form()) !== JSON.stringify(this.baseline());
  }

  private toPayload(state: ApplyProfileFormState): ApplyProfile {
    const years = state.years_of_experience.trim();
    const parsedYears = years ? Number.parseInt(years, 10) : NaN;
    return {
      first_name: state.first_name.trim() || null,
      last_name: state.last_name.trim() || null,
      preferred_name: state.preferred_name.trim() || null,
      work_authorization: state.work_authorization.trim() || null,
      work_authorization_status: state.work_authorization_status,
      requires_visa_sponsorship: sponsorshipRequirement(state.work_authorization_status),
      desired_salary: state.desired_salary.trim() || null,
      years_of_experience: Number.isNaN(parsedYears) ? null : parsedYears,
      career_level: state.career_level || null,
      expected_graduation: state.expected_graduation.trim() || null,
      willing_to_relocate: boolFromTri(state.willing_to_relocate),
      start_availability: state.start_availability.trim() || null,
      screening_answers: state.screening_answers
        .map((a) => ({ question: a.question.trim(), answer: a.answer.trim() }))
        .filter((a) => a.question || a.answer),
    };
  }

  save(): void {
    if (!this.isDirty() || this.saving()) return;
    this.saving.set(true);
    this.error.set('');
    this.profileService
      .setApplyProfile(this.toPayload(this.form()))
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        // finalize() also covers unsubscribe. takeUntilDestroyed tears the
        // stream down without calling next or error, which would otherwise
        // strand the button on "Saving…" forever with no feedback.
        finalize(() => this.saving.set(false)),
      )
      .subscribe({
        next: (saved) => {
          const snap = snapshot(saved);
          this.form.set(snap);
          this.baseline.set(snap);
          this.savedFlash.set(true);
          setTimeout(() => this.savedFlash.set(false), environment.transientFeedbackMs);
        },
        error: (err) => {
          this.error.set(err?.error?.detail ?? 'Failed to save your apply profile');
        },
      });
  }
}
