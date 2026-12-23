import { KeywordMention } from '@core/contracts/keyword-mention.model';

/** How much of a posting's vocabulary the CV that would be sent already uses. */
export interface KeywordReport {
  tailored: boolean;
  cv_language: string;
  coverage: number | null;
  present: KeywordMention[];
  /** In the profile CV but lost from the tailored one. */
  recoverable: KeywordMention[];
  missing: KeywordMention[];
  warnings: string[];
}
