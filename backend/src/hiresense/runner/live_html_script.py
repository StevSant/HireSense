from __future__ import annotations

from hiresense.runner.chosen_option_attr import CHOSEN_OPTION_ATTR

# Marks a file input with the names of the files attached to it.
ATTACHED_FILES_ATTR = "data-hiresense-files"

# Returns the page's HTML with what each control holds right now written into
# it. Plain page HTML only carries the values a page was served with: text typed
# by the agent and files it attached live in DOM properties, so without this the
# agent sees its own fills as empty fields and repeats them. The values go into
# a copy; the live page is never modified. Passwords are left out.
LIVE_HTML_SCRIPT = """
() => {
  const CONTROLS = "input, textarea, select";
  const copy = document.documentElement.cloneNode(true);
  const live = document.documentElement.querySelectorAll(CONTROLS);
  const copied = copy.querySelectorAll(CONTROLS);
  live.forEach((el, i) => {
    const target = copied[i];
    const tag = el.tagName.toLowerCase();
    if (tag === "textarea") {
      target.textContent = el.value;
    } else if (tag === "select") {
      const options = Array.from(el.options);
      // With nothing preselected, browsers show the first enabled option. That
      // is not an answer, and neither is a placeholder with an empty value.
      const shownByDefault = options.some((option) => option.defaultSelected)
        ? undefined
        : options.find((option) => !option.disabled);
      options.forEach((option, n) => {
        const chosen = option.selected && option.value && option !== shownByDefault;
        target.options[n].toggleAttribute("selected", Boolean(chosen));
      });
    } else if (el.type === "file") {
      const names = Array.from(el.files || [], (file) => file.name).join(", ");
      if (names) target.setAttribute("%s", names);
    } else if (["checkbox", "radio"].includes(el.type)) {
      target.toggleAttribute("checked", el.checked);
    } else if ((el.getAttribute("role") || "").toLowerCase() === "combobox") {
      // react-select, which Greenhouse uses, keeps the choice in a sibling.
      const control = el.closest('[class*="__control"]');
      const shown = control
        ? control.querySelectorAll('[class*="__single-value"], [class*="__multi-value__label"]')
        : [];
      const chosen = Array.from(shown, (node) => node.textContent).join(", ") || el.value;
      if (chosen) target.setAttribute("%s", chosen);
    } else if (el.type !== "password") {
      target.setAttribute("value", el.value);
    }
  });
  return "<!DOCTYPE html>" + copy.outerHTML;
}
""" % (ATTACHED_FILES_ATTR, CHOSEN_OPTION_ATTR)
