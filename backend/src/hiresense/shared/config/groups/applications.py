from pydantic import Field
from pydantic_settings import BaseSettings


class ApplicationsSettings(BaseSettings):
    """LaTeX compiler settings + generated-CV output directory."""

    # LaTeX
    latex_compiler: str = "xelatex"
    latex_timeout_seconds: float = 60.0
    cv_directory: str = "./cvs"

    # Largest page body read when importing a posting from its link.
    link_import_max_bytes: int = Field(default=3_000_000, ge=10_000, le=20_000_000)
    # Total time allowed for that read, redirects and retries included.
    link_import_timeout_seconds: float = Field(default=20.0, gt=0, le=120)
