/** What the backend could read from a posting's page. Blank means the page did not say. */
export interface PostingDraft {
  url: string;
  title: string;
  company: string;
  description: string;
  location: string | null;
  remote_modality: 'remote' | null;
  salary_range: string | null;
  source: string | null;
  posted_date: string | null;
  existing_application_id: string | null;
}
