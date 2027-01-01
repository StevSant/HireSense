from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings


class SubmissionSettings(BaseSettings):
    """Auto-apply agent: the outbound submission queue and its local runner."""

    # --- Master switch (Autopilot Phase 5) ---
    # Gates the entire outbound path. Default OFF: this submits applications to
    # real employers under the candidate's name -- it is opted into deliberately.
    autopilot_submit_enabled: bool = False
    # Match score (0-1) a draft must clear before its packet is machine-approved.
    autopilot_submit_min_score: float = Field(default=0.75, ge=0.0, le=1.0)
    # Attempts enqueued per calendar day. Bounds the blast radius of a bad batch.
    autopilot_submit_daily_cap: int = Field(default=10, ge=0, le=500)

    # --- The confidence gate ---
    # Minimum per-field confidence across all REQUIRED fields for the agent to
    # submit unattended. Below this the attempt escalates to the review queue.
    submission_confidence_threshold: float = Field(default=0.75, ge=0.0, le=1.0)
    # Retries after a runner lease expires (crash / kill), per attempt.
    submission_max_attempts: int = Field(default=2, ge=1, le=10)
    # How long a runner holds a claimed attempt before it returns to the queue.
    submission_lease_seconds: int = Field(default=300, ge=30, le=3600)
    # The audit tape (submission_events) is kept forever by default: it is the
    # evidence of what went out under the candidate's name. When > 0, navigate
    # and click steps older than this many days are pruned as each attempt
    # finishes; fill, upload, llm_decision, escalate, submit and error entries
    # are NEVER pruned. 0 = never prune anything.
    submission_mechanical_event_retention_days: int = Field(default=0, ge=0, le=3650)

    # --- The local runner (`uv run apply-agent`) ---
    # Chrome DevTools Protocol endpoint of the candidate's own browser. Start
    # Chrome with --remote-debugging-port=9222 to expose it.
    apply_agent_cdp_url: str = "http://localhost:9222"
    # Backend base URL the runner calls back into.
    apply_agent_api_base: str = "http://localhost:8000"
    # Bearer token the runner authenticates with (same identity tokens as the UI).
    apply_agent_api_token: SecretStr = SecretStr("")
    # Hard ceiling on agent steps per attempt, so a loop on a broken form ends.
    apply_agent_max_steps: int = Field(default=25, ge=1, le=200)
    # How long the captcha probe waits for a Cloudflare Turnstile widget to
    # render before judging it. A widget still unrendered after this escalates
    # the attempt (fail closed). Must be > 0: Playwright treats 0 as "forever".
    apply_agent_challenge_settle_ms: int = Field(default=5000, ge=100, le=60000)
    # How long, after a live submit click, the runner waits for the submit
    # control to leave the page (navigation or the form being replaced). Still
    # there after this -> the attempt escalates instead of reporting success.
    apply_agent_submit_confirm_ms: int = Field(default=15000, ge=100, le=120000)
    # Once the submit control has left the page, how long to wait before checking
    # that it STAYED gone. An SPA that swaps the button for a spinner and then
    # re-renders the form with errors must not be reported as submitted. Unless
    # the URL changed, the form's other fields must be gone too after this.
    apply_agent_submit_settle_ms: int = Field(default=1500, ge=100, le=30000)
    # How long to wait for a dropdown on the form to list its options. One that
    # lists none in time is left to the candidate.
    apply_agent_options_ms: int = Field(default=2000, ge=100, le=30000)
    # Dry run: fill everything, capture evidence, but DO NOT click submit.
    # Ships ON. Turn off only after reviewing the audit tape of a few real runs.
    apply_agent_dry_run: bool = True
