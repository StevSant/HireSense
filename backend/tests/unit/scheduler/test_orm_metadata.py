# Importing the registry must register the scheduler tables on Base.metadata.
import hiresense.shared.infrastructure.registry  # noqa: F401
from hiresense.shared.infrastructure.database import Base


def test_scheduler_tables_registered():
    tables = set(Base.metadata.tables)
    assert "scheduler_job_runs" in tables
    assert "scheduler_job_toggles" in tables
