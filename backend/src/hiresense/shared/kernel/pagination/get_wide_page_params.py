from __future__ import annotations

from hiresense.shared.kernel.pagination.make_page_params import make_page_params

# For list endpoints that used to return every row: an omitted ``?limit``
# defaults to ``MAX_PAGE_SIZE`` instead of ``DEFAULT_PAGE_SIZE``, so a client
# that never paged keeps receiving the whole list at today's data volumes while
# the response still has a ceiling. Clients that must see every row page
# through to ``total``.
get_wide_page_params = make_page_params(
    default_setting="max_page_size",
    maximum_setting="max_page_size",
    fallback_default=500,
    fallback_maximum=500,
)
