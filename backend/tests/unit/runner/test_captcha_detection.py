"""Captcha detection must fire on a real challenge and only on a real challenge.

The regression these guard: an earlier detector substring-searched the whole page
source for "recaptcha"/"turnstile". Greenhouse ships a
GOOGLE_RECAPTCHA_INVISIBLE_KEY inside a JS config blob on every job page, so
every Greenhouse posting escalated immediately and auto-apply was dead on the
most common ATS. Verified against a live Cloudflare/Greenhouse page 2026-08-30.
"""

from hiresense.runner import serialize_dom


def _detect(body: str) -> bool:
    return serialize_dom(f"<html><body>{body}</body></html>", url="https://x.test")[
        "captcha_detected"
    ]


# --- must NOT fire -------------------------------------------------------


def test_greenhouse_invisible_recaptcha_config_blob_is_not_a_challenge():
    body = (
        '<script>window.CONFIG = {"DROPBOX_CHOOSER_API_KEY":"abc",'
        '"GOOGLE_RECAPTCHA_INVISIBLE_KEY":"6LfmcbcpAAAAAChNTbhUShzUOAMj_wY9LQIvLFX0"};'
        "</script>"
        '<form><input id="first_name" name="first_name" required /></form>'
    )
    assert _detect(body) is False


def test_the_word_recaptcha_in_page_copy_is_not_a_challenge():
    body = "<p>We use reCAPTCHA and Cloudflare Turnstile to protect this site.</p>"
    assert _detect(body) is False


def test_form_fields_survive_a_page_that_merely_mentions_recaptcha():
    obs = serialize_dom(
        '<html><body><script>var k="GOOGLE_RECAPTCHA_INVISIBLE_KEY";</script>'
        '<form><label for="email">Email *</label>'
        '<input id="email" name="email" required /></form></body></html>',
        url="https://x.test",
    )
    assert obs["captcha_detected"] is False
    assert [f["selector"] for f in obs["fields"]] == ["#email"]


def test_invisible_widget_container_does_not_block():
    body = '<div class="g-recaptcha" data-size="invisible" data-sitekey="k"></div>'
    assert _detect(body) is False


def test_greenhouse_enterprise_anchor_frame_does_not_block():
    """The real shape observed on a live Cloudflare/Greenhouse posting.

    Every reCAPTCHA-protected page carries an `anchor` badge frame. It is not a
    challenge, and this exact URL made all four sampled Greenhouse jobs escalate
    before the fix.
    """
    body = (
        '<iframe src="https://www.recaptcha.net/recaptcha/enterprise/anchor?ar=1&k=6Lfmcbcp">'
        "</iframe>"
    )
    assert _detect(body) is False


def test_hidden_recaptcha_response_textarea_does_not_block():
    """reCAPTCHA injects this textarea to hold its token. It is not a widget --
    a substring match on `g-recaptcha` used to flag it on every Greenhouse form."""
    body = '<textarea class="g-recaptcha-response" style="display:none"></textarea>'
    assert _detect(body) is False


def test_invisible_anchor_iframe_does_not_block():
    body = (
        '<iframe src="https://www.google.com/recaptcha/api2/anchor?k=abc&size=invisible"></iframe>'
    )
    assert _detect(body) is False


# --- must fire -----------------------------------------------------------


def test_visible_recaptcha_widget_blocks():
    assert _detect('<div class="g-recaptcha" data-sitekey="k"></div>') is True


def test_hcaptcha_widget_blocks():
    assert _detect('<div class="h-captcha" data-sitekey="k"></div>') is True


def test_recaptcha_and_hcaptcha_still_block_next_to_a_deferred_turnstile():
    """Deferring Turnstile must not weaken the other vendors' rules."""
    turnstile = '<div class="cf-turnstile" data-sitekey="k"></div>'
    assert _detect(turnstile + '<div class="g-recaptcha" data-sitekey="k"></div>') is True
    assert _detect(turnstile + '<div class="h-captcha" data-sitekey="k"></div>') is True


# --- Turnstile: deferred to the driver probe (#251) ------------------------
#
# Turnstile's invisible / non-interactive modes are a dashboard setting that no
# attribute carries, so the serializer cannot tell a passive widget from one
# asking for a click. Rendered against Cloudflare's test sitekeys in Chromium,
# every mode produced the SAME light-DOM markup below (the frame lives in a
# closed shadow root); only the rendered geometry differed. The serializer
# therefore leaves Turnstile to `PlaywrightDriver.challenge_present()`, which
# measures that geometry and is covered in `test_playwright_probe.py`.

# The light DOM Turnstile leaves behind once rendered, in every mode.
_RENDERED_TURNSTILE = (
    '<div class="cf-turnstile" data-sitekey="0x4AAAAAAA"><div><div></div>'
    '<input type="hidden" name="cf-turnstile-response" id="cf-chl-widget-abc_response" '
    'value="XXXX.DUMMY.TOKEN.XXXX"></div></div>'
)


def test_rendered_turnstile_container_is_left_to_the_probe():
    assert _detect(_RENDERED_TURNSTILE) is False


def test_interaction_only_turnstile_is_left_to_the_probe():
    body = '<div class="cf-turnstile" data-sitekey="k" data-appearance="interaction-only"></div>'
    assert _detect(body) is False


def test_unrendered_turnstile_container_is_left_to_the_probe():
    """The probe waits for it to render, then measures it."""
    assert _detect('<div class="cf-turnstile" data-sitekey="k"></div>') is False


def test_turnstile_frame_url_is_left_to_the_probe():
    """Every Turnstile frame carries `/cdn-cgi/challenge-platform/`, which the
    generic `/challenge` rule matches whatever the mode. The URL cannot decide."""
    body = (
        '<iframe src="https://challenges.cloudflare.com/cdn-cgi/challenge-platform/h/g/'
        'turnstile/f/av0/rch/abc/0x4AAAAAAA/auto/fbE/new/normal?lang=auto"></iframe>'
    )
    assert _detect(body) is False


def test_turnstile_response_field_does_not_affect_field_extraction():
    obs = serialize_dom(
        f'<html><body><form><input id="email" name="email" />{_RENDERED_TURNSTILE}'
        "</form></body></html>",
        url="https://x.test",
    )
    assert [f["selector"] for f in obs["fields"]] == ["#email"]


def test_interactive_challenge_iframe_blocks():
    body = '<iframe src="https://www.google.com/recaptcha/api2/bframe?k=abc"></iframe>'
    assert _detect(body) is True


def test_arkose_challenge_iframe_blocks():
    body = '<iframe src="https://client-api.arkoselabs.com/fc/gc/challenge?k=x"></iframe>'
    assert _detect(body) is True
