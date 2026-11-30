import { PagedResult } from '@core/contracts/paged-result.model';

/**
 * The backend's shared pagination envelope (`Page[T]` in `shared/kernel`).
 *
 * Every paginated list endpoint returns this shape: one window of `items`,
 * the server-side `total` of matching rows, the `limit`/`offset` that window
 * was served for, and the derived `total_pages`. It structurally satisfies
 * {@link PagedResult}, so a page can feed `fetchAllPages` directly.
 */
export interface Page<T> extends PagedResult<T> {
  readonly limit: number;
  readonly offset: number;
  readonly total_pages: number;
}
