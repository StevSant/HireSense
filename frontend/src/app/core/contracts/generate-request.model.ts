import { OutreachAudience } from '@core/contracts/outreach-audience.model';

export interface GenerateRequest {
  application_id: string;
  contact_name?: string;
  channel?: string;
  audience?: OutreachAudience;
  video_url?: string;
}
