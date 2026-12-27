import { daysSince } from './days-since';

const DAYS_PER_MONTH = 30;
const DAYS_PER_YEAR = 365;

/** "today", "yesterday", "12 days ago", "3 months ago"; empty without a date. */
export function relativeAge(date: string | null | undefined): string {
  const days = daysSince(date);
  if (days === null) return '';
  const format = new Intl.RelativeTimeFormat('en', { numeric: 'auto' });
  if (days < DAYS_PER_MONTH) return format.format(-days, 'day');
  if (days < DAYS_PER_YEAR) return format.format(-Math.floor(days / DAYS_PER_MONTH), 'month');
  return format.format(-Math.floor(days / DAYS_PER_YEAR), 'year');
}
