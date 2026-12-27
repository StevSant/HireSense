const MS_PER_DAY = 86_400_000;

/** Whole days since a date (never negative), or null when there is none. */
export function daysSince(date: string | null | undefined): number | null {
  const time = date ? Date.parse(date) : NaN;
  if (Number.isNaN(time)) return null;
  return Math.max(0, Math.floor((Date.now() - time) / MS_PER_DAY));
}
