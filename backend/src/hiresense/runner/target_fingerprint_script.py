from __future__ import annotations

# Runs in the browser against the ONE element a selector resolved to, and reads
# back the same two facts the serializer recorded for it: its label and its raw
# type. It mirrors `dom_serializer._label_for` / `_field_type` step for step --
# for file inputs the title of the enclosing labelled group, then
# `label[for=id]`, then an enclosing <label>, then aria-label / placeholder /
# title / name, then (for buttons and submit inputs) the element's own text --
# and drops the same script/style/noscript/svg/template subtrees the serializer
# strips before reading text. Whitespace and case are normalised on the Python
# side, so differences in how BeautifulSoup and the DOM join text nodes do not
# register as a mismatch.
TARGET_FINGERPRINT_SCRIPT = """
(el) => {
  const SKIP = "script, style, noscript, svg, template";
  const textOf = (node) => {
    const copy = node.cloneNode(true);
    copy.querySelectorAll(SKIP).forEach((n) => n.remove());
    return copy.textContent || "";
  };
  const attr = (name) => el.getAttribute(name) || "";
  const tag = el.tagName.toLowerCase();

  let rawType;
  if (tag === "textarea") rawType = "textarea";
  else if (tag === "select") rawType = "select";
  else if (tag === "button") rawType = (attr("type") || "submit").toLowerCase();
  else if (attr("role").toLowerCase() === "combobox") rawType = "combobox";
  else rawType = (attr("type") || "text").toLowerCase();

  let label = null;
  if (rawType === "file") {
    const group = el.closest('[role="group"][aria-labelledby]');
    const title =
      group && document.getElementById(group.getAttribute("aria-labelledby").trim());
    if (title) label = textOf(title);
  }
  const id = attr("id");
  if (label === null && id) {
    const root = el.getRootNode();
    const match = Array.from(root.querySelectorAll("label")).find(
      (l) => l.getAttribute("for") === id
    );
    if (match) label = textOf(match);
  }
  if (label === null && el.parentElement) {
    const wrapper = el.parentElement.closest("label");
    if (wrapper) label = textOf(wrapper);
  }
  if (label === null) {
    for (const name of ["aria-label", "placeholder", "title", "name"]) {
      if (attr(name)) {
        label = attr(name);
        break;
      }
    }
  }
  if (label === null) label = "";
  if ((tag === "button" || rawType === "submit") && !label.trim()) {
    label = textOf(el);
  }
  return { label: label, field_type: rawType };
}
"""
