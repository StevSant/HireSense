from __future__ import annotations

from hiresense.shared.kernel.pagination.make_page_params import make_page_params

# The stock pagination dependency: ``DEFAULT_PAGE_SIZE`` default, clamped to
# ``MAX_PAGE_SIZE``. Call ``make_page_params`` for a module-specific window.
get_page_params = make_page_params()
