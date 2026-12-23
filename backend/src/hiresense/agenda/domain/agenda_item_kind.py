from __future__ import annotations

import enum


class AgendaItemKind(str, enum.Enum):
    INTERVIEW_UPCOMING = "interview_upcoming"
    INTERVIEW_DEBRIEF = "interview_debrief"
    OFFER_DECISION = "offer_decision"
    FOLLOW_UP = "follow_up"
    APPLY = "apply"
    NO_RESPONSE = "no_response"
    POSTING_CLOSED = "posting_closed"
