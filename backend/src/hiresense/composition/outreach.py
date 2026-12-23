from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from hiresense.composition.shared_infra import SharedInfra
from hiresense.outreach.api.provider import OutreachProvider
from hiresense.outreach.domain import OutreachMessageGenerator, OutreachService
from hiresense.outreach.infrastructure import OutreachRepository, SmtpEmailSender


@dataclass(frozen=True)
class OutreachBuild:
    provider: OutreachProvider
    service: OutreachService
    repository: OutreachRepository


def build_outreach(
    infra: SharedInfra,
    tracked: Any,
    tracking_service: Any,
    profile_service: Any,
    research_service: Any,
    *,
    portfolio_citation: Any = None,
) -> OutreachBuild:
    s = infra.settings
    sender = SmtpEmailSender(
        host=s.smtp_host,
        port=s.smtp_port,
        username=s.smtp_username,
        password=s.smtp_password,
        from_email=s.outreach_from_email,
        use_tls=s.smtp_use_tls,
        timeout=s.smtp_timeout,
        allow_insecure=s.smtp_allow_insecure,
    )
    repository = OutreachRepository(session_factory=infra.sync_session_factory)
    service = OutreachService(
        tracking_service=tracking_service,
        profile_service=profile_service,
        research_service=research_service,
        generator=OutreachMessageGenerator(llm=tracked("outreach_message")),
        repo=repository,
        style_guide_path=s.outreach_style_guide_path,
        followup_cadence_days=s.outreach_followup_cadence_days,
        max_chars=s.outreach_max_chars,
        language=s.default_language,
        portfolio_citation=portfolio_citation,
        sender=sender,
        allowed_recipient_domains=tuple(s.outreach_allowed_recipient_domains),
    )
    return OutreachBuild(
        provider=OutreachProvider(outreach_service=service),
        service=service,
        repository=repository,
    )
