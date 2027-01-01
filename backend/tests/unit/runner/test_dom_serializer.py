from pathlib import Path

from hiresense.runner import serialize_dom

FIXTURE = Path(__file__).parent.parent.parent / "fixtures" / "greenhouse_apply.html"


def _observation():
    return serialize_dom(
        FIXTURE.read_text(encoding="utf-8"),
        url="https://boards.greenhouse.io/acme/jobs/1",
        title="Apply",
    )


def _by_label():
    return {f["label"]: f for f in _observation()["fields"]}


def test_extracts_labelled_fields():
    labels = set(_by_label())
    assert "First Name *" in labels
    assert "Email *" in labels
    assert "Resume/CV *" in labels


def test_label_resolves_through_a_wrapping_label_element():
    # last_name has no id, so its label can only come from the wrapping <label>.
    fields = _observation()["fields"]
    last_name = next(f for f in fields if f["selector"] == 'input[name="last_name"]')
    assert "Last Name" in last_name["label"]


def test_marks_required_fields():
    fields = _by_label()
    assert fields["First Name *"]["required"] is True
    assert fields["How did you hear about us?"]["required"] is False


def test_scripts_and_styles_are_stripped():
    obs = _observation()
    assert "alert(" not in obs["page_text"]
    assert "dataLayer" not in obs["page_text"]
    assert "font-family" not in obs["page_text"]


def test_page_text_keeps_the_human_readable_content():
    assert "payments infrastructure" in _observation()["page_text"]


def test_hidden_inputs_are_dropped():
    selectors = {f["selector"] for f in _observation()["fields"]}
    assert not any("csrf" in s for s in selectors)


def test_file_input_is_typed_as_file():
    assert _by_label()["Resume/CV *"]["field_type"] == "file"


def test_textarea_is_typed_as_textarea():
    assert _by_label()["Why do you want to work at Acme? *"]["field_type"] == "textarea"


def test_select_carries_its_options_and_current_value():
    field = _by_label()["Will you require visa sponsorship? *"]
    assert field["field_type"] == "select"
    assert "Yes" in field["options"] and "No" in field["options"]
    assert field["current_value"] == "No"


def test_submit_button_is_captured():
    fields = _observation()["fields"]
    submit = next(f for f in fields if f["selector"] == "#submit_app")
    assert submit["field_type"] == "submit"
    assert submit["label"] == "Submit Application"


def test_selector_prefers_id_then_name():
    assert _by_label()["First Name *"]["selector"] == "#first_name"
    selectors = {f["selector"] for f in _observation()["fields"]}
    assert 'input[name="last_name"]' in selectors


def test_captcha_is_detected_from_a_challenge_iframe():
    """Only the challenge frame (`bframe`) blocks; see test_captcha_detection.py."""
    html = (
        '<html><body><iframe src="https://www.google.com/recaptcha/api2/bframe?k=x">'
        "</iframe></body></html>"
    )
    assert serialize_dom(html, url="https://x.test")["captcha_detected"] is True


def test_clean_page_reports_no_captcha():
    assert _observation()["captcha_detected"] is False


def test_title_falls_back_to_the_document_title():
    obs = serialize_dom(FIXTURE.read_text(encoding="utf-8"), url="https://x.test", title="")
    assert "Senior Backend Engineer" in obs["title"]


def test_empty_html_is_handled():
    obs = serialize_dom("", url="https://x.test")
    assert obs["fields"] == []
    assert obs["captcha_detected"] is False


_GREENHOUSE_UPLOAD = """
<div role="group" aria-labelledby="upload-label-resume" aria-required="true">
  <div id="upload-label-resume">Resume/CV<span>*</span></div>
  <button type="button">Attach</button>
  <label for="resume">Attach</label><input id="resume" type="file"{attached}>
</div>
"""


def test_upload_is_described_by_its_group_not_by_attach():
    """Greenhouse labels the input "Attach"; the group says what goes there."""
    obs = serialize_dom(_GREENHOUSE_UPLOAD.format(attached=""), url="https://x.test")
    (field,) = [f for f in obs["fields"] if f["field_type"] == "file"]
    assert field["label"] == "Resume/CV *"
    assert field["required"] is True
    assert field["current_value"] is None


def test_an_attached_file_counts_as_filled():
    html = _GREENHOUSE_UPLOAD.format(attached=' data-hiresense-files="cv.pdf"')
    obs = serialize_dom(html, url="https://x.test")
    (field,) = [f for f in obs["fields"] if f["field_type"] == "file"]
    assert field["current_value"] == "cv.pdf"


def _fields(html):
    return serialize_dom(html, url="https://x.test")["fields"]


def test_a_searchable_dropdown_is_not_reported_as_a_text_box():
    (field,) = _fields('<label for="v">Visa?</label><input id="v" type="text" role="combobox">')
    assert field["field_type"] == "combobox"


def test_an_unticked_checkbox_is_not_filled():
    off, on = _fields(
        '<input id="a" type="checkbox" value="yes" required>'
        '<input id="b" type="checkbox" value="yes" checked>'
    )
    assert off["current_value"] is None
    assert on["current_value"] == "yes"


def test_one_chosen_radio_answers_its_whole_group():
    fields = _fields(
        '<input id="y" type="radio" name="g" value="yes" required>'
        '<input id="n" type="radio" name="g" value="no" checked>'
        '<input id="o" type="radio" name="other" value="x" required>'
    )
    assert [f["current_value"] for f in fields] == ["no", "no", None]


def test_hidden_helper_inputs_are_not_questions():
    """Greenhouse backs each required dropdown with an unlabelled, hidden input."""
    (field,) = _fields(
        '<body><label for="v">Visa?*</label>'
        '<div><input id="v" type="text" role="combobox" aria-required="true">'
        '<input required tabindex="-1" aria-hidden="true" value=""></div></body>'
    )
    assert field["selector"] == "#v"
    assert field["required"] is True
