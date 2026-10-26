"""Passive, text-free website adapter diagnostics; never navigate, fill or click."""

from app.deepseek import selectors
from app.deepseek.observer import status_metadata


def observer_health(value, idle_seconds):
    metadata = status_metadata(value)
    if metadata is None:
        state = "not_installed"
    elif not metadata.get("active"):
        state = "idle"
    elif metadata.get("delivery_failures", 0):
        state = "delivery_interrupted"
    elif metadata.get("last_change_age_ms", 0) >= idle_seconds * 1000:
        state = "waiting_without_new_content"
    elif metadata.get("reasoning_chars", 0) and not metadata.get("content_chars", 0):
        state = "thinking"
    else:
        state = "observing"
    return {
        "state": state,
        "metadata": metadata,
        "replay_allowed": False,
        "runbook": "maintenance/02-response-capture.md",
    }


SCRIPT = """config => {
  const visible = el => getComputedStyle(el).visibility !== 'hidden' &&
    el.getBoundingClientRect().width > 0 && el.getBoundingClientRect().height > 0;
  const result = {};
  for (const [name, selector] of Object.entries(config)) {
    try {
      const nodes = [...document.querySelectorAll(selector)];
      result[name] = {valid:true, matches:nodes.length, visible:nodes.filter(visible).length};
      if (name === 'assistant') result[name].unsafe_overlap = nodes.some(el =>
        el.matches('[data-role="user"],[data-message-author-role="user"],textarea,input') ||
        el.closest('[data-role="user"],[data-message-author-role="user"]') ||
        el.querySelector('[data-role="user"],[data-message-author-role="user"],textarea,input') ||
        el.matches(config.reasoning) || el.closest(config.reasoning));
    } catch { result[name] = {valid:false}; }
  }
  return result;
}"""


async def inspect_ui(page, settings):
    """Report candidate drift, never claim an empty/new chat is broken."""
    counts = await page.evaluate(
        SCRIPT,
        {
            "input": settings.input_selector or selectors.INPUT,
            "assistant": settings.assistant_selector or selectors.ASSISTANT,
            "reasoning": settings.reasoning_selector or selectors.REASONING,
            "auth": selectors.AUTH,
            "challenge": selectors.CHALLENGE,
        },
    )
    if any(not item["valid"] for item in counts.values()):
        state = "invalid_selector"
    elif counts["auth"]["visible"] or counts["challenge"]["visible"]:
        state = "manual_verification_required"
    elif counts["assistant"].get("unsafe_overlap"):
        state = "unsafe_answer_selector"
    elif counts["input"]["visible"] != 1:
        state = "input_missing_or_ambiguous"
    else:
        state = "controls_detected"
    return {"state": state, "selectors": counts, "runbook": "maintenance/01-website-ui.md"}
