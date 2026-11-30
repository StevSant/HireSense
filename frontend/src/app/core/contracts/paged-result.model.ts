/**
 * A list of rows plus the server's total row count.
 *
 * This is the minimal shape client code works with: a single backend
 * {@link Page} satisfies it, and so does the result of walking a paged
 * endpoint to completion with `fetchAllPages`.
 *
 * `total` is the number of rows that match on the server — it is independent of
 * how many are in `items`, which is bounded by the requested page size.
 */
export interface PagedResult<T> {
  readonly items: T[];
  readonly total: number;
}
