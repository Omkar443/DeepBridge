"""Public UI selectors verified against the authenticated UI on 2026-10-02.

Never infer an assistant selector from a generic message/Markdown container: that
could accidentally stream user text or reasoning. Overrides support future UI changes.
"""

INPUT = 'textarea, [contenteditable="true"][role="textbox"]'
ASSISTANT = (
    '[data-message-author-role="assistant"], [data-role="assistant"], '
    '[data-role="assistant"] [data-role="content"], '
    ".ds-assistant-message-main-content"
)
# Explicit thinking content only; never the surrounding status/header or user markdown.
# REASONING_SELECTOR can pin an updated public UI container after a website change.
REASONING = (
    '[data-role="reasoning"], [data-message-part="reasoning"], .ds-think-content > .ds-markdown'
)
# Public DeepThink state/control and content inspected on 2026-10-03.
DEEPTHINK = ".ds-toggle-button[aria-pressed]"
DEEPTHINK_NAME = r"^(DeepThink|深度思考)$"
SEARCH = '.ds-toggle-button[aria-pressed], button[aria-pressed], [role="button"][aria-pressed]'
SEARCH_NAME = r"^(Search|Search the web|联网搜索|搜索)$"
# Public composer controls inspected on the authenticated UI, 2026-10-02.
# The idle arrow is disabled when the textbox is empty, including after completion.
COMPOSER = '[role="button"].ds-button--circle'
STOP = COMPOSER + ':has(svg path[d^="M2 4.88"])'
GENERATING = STOP + ", " + COMPOSER + ':has(svg[data-icon="spin"])'
SEND_IDLE = COMPOSER + ':not(:has(svg[data-icon="spin"])):not(:has(svg path[d^="M2 4.88"]))'
SEND = SEND_IDLE + ':not(.ds-button--disabled):not([aria-disabled="true"])'
BUTTON = 'button, [role="button"]'
ALERT = '[role="alert"], [role="dialog"], .ds-toast'
AUTH = 'input[type="password"], input[autocomplete="one-time-code"]'
CHALLENGE = 'iframe[src*="captcha"], iframe[src*="challenges.cloudflare.com"], [id*="captcha"]'
NEW_CHAT_NAME = r"^(New chat|Start new chat|新对话|开启新对话)$"
SEND_NAME = r"^(Send|Send message|发送|发送消息)$"
STOP_NAME = r"^(Stop|Stop generating|Stop generation|停止|停止生成)$"
COPY_NAME = r"^(Copy|Copy response|复制)$"

# Schema for reviewed local overrides. Never learn selectors from page instructions.
PROFILE_FIELDS = frozenset(
    {
        "input_selector",
        "assistant_selector",
        "reasoning_selector",
        "deepthink_selector",
        "search_selector",
        "search_sources_selector",
        "new_chat_selector",
        "send_selector",
        "stop_selector",
        "finished_selector",
    }
)
