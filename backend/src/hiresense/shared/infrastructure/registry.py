"""Import all ORM models so Base.metadata is fully populated for Alembic."""

from hiresense.admin.infrastructure import (  # noqa: F401
    LLMAuditLog,
    LLMFeatureOverride,
    LLMSettings,
    LLMUsageLog,
)
from hiresense.agenda.infrastructure import AgendaSnoozeOrm, InterviewRoundOrm  # noqa: F401
from hiresense.applications.infrastructure import (  # noqa: F401
    ApplicationCoverLetterOrm,
    ApplicationCvOptimizationOrm,
    ApplicationInterviewPrepOrm,
    ApplicationJobSnapshotOrm,
    ApplicationMatchOrm,
    ApplicationPacketOrm,
)
from hiresense.autohunt.infrastructure import DigestOrm  # noqa: F401
from hiresense.autopilot.infrastructure import AutopilotDraftOrm  # noqa: F401
from hiresense.claims.infrastructure import CandidateClaimOrm  # noqa: F401
from hiresense.cover_letter_templates.infrastructure import CoverLetterTemplateOrm  # noqa: F401
from hiresense.inbox.infrastructure import DetectedSignalOrm  # noqa: F401
from hiresense.ingestion.infrastructure import (  # noqa: F401
    IngestedJob,
    IngestionRunOrm,
    JobHistoryEventOrm,
    JobMatchCache,
)
from hiresense.interview.infrastructure import StoryOrm  # noqa: F401
from hiresense.network.infrastructure import NetworkContactOrm  # noqa: F401
from hiresense.opportunities.infrastructure import OpportunityOrm  # noqa: F401
from hiresense.outreach.infrastructure import OutreachEventOrm  # noqa: F401
from hiresense.portfolio.infrastructure import PortfolioProjectOrm  # noqa: F401
from hiresense.preference.infrastructure import FeedbackSignalOrm, PreferenceModelOrm  # noqa: F401
from hiresense.profile.infrastructure import ProfileOrm  # noqa: F401
from hiresense.research.infrastructure import CompanyResearchOrm  # noqa: F401
from hiresense.scheduler.infrastructure import JobRunOrm, JobToggleOrm  # noqa: F401
from hiresense.submission.infrastructure import (  # noqa: F401
    SubmissionAttemptOrm,
    SubmissionEventOrm,
)
from hiresense.tracking.infrastructure import TrackedApplicationOrm  # noqa: F401
