export interface CoverLetterTemplateUpsert {
  name?: string;
  tone?: string;
  language?: string;
  opening?: string;
  body?: string;
  signature?: string;
  is_default?: boolean;
}
