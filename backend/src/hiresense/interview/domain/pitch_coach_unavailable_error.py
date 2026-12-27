from hiresense.interview.domain.pitch_coach_error import PitchCoachError


class PitchCoachUnavailableError(PitchCoachError):
    """No LLM is configured, so no feedback can be generated."""
