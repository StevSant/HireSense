from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from hiresense.profile.domain import CandidateProfile
from hiresense.submission.infrastructure import AttemptContextBuilder


async def _cv_text(raw, **kw):
    profiles = AsyncMock()
    profiles.get_current_profile.return_value = CandidateProfile(id="p", name="Ada", raw_tex=raw)
    builder = AttemptContextBuilder(profile_service=profiles, **kw)
    return (await builder.build(SimpleNamespace(job_id="j"))).cv_text


@pytest.mark.parametrize(
    "raw",
    [
        r"\begin{document}\textbf{Python} developer \\ cut costs 40\% % note" + "\n\\end{document}",
        "Python developer\ncut costs 40%",
    ],
    ids=["latex", "plain-text"],
)
async def test_the_cv_is_passed_as_plain_text(raw):
    assert "Python developer cut costs 40%" in await _cv_text(raw)


async def test_the_cv_is_capped():
    assert await _cv_text("abcdef", cv_char_limit=3) == "abc"
