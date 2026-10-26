# 1. DeepSeek website controls

Owner: `app/deepseek/selectors.py`, `adapter.py`, `challenges.py`, `diagnostics.py`.
Configuration: `Settings` in `app/config.py`; `examples/ui-selectors.json`.

Symptoms: `ui_not_ready`, `ui_input_ambiguous`, `ui_selector_invalid`, missing Send,
or input no longer found after the provider changes its website.

1. Run `deepbridge --doctor 1`. Check area 3 first if it reports login/verification.
2. Open the existing provider tab. Do not clear its profile or create another chat.
3. Inspect the actual composer and assistant answer elements in browser DevTools.
   A normal empty chat has no assistant messages; zero answers alone is not drift.
4. Copy `examples/ui-selectors.json` to a private editable JSON file. Set
   `UI_SELECTOR_PROFILE=path/to/file.json` in the Windows gateway `.env`.
   Only schema 1 and the selector names listed in `PROFILE_FIELDS` are accepted.
   Nonempty individual `*_SELECTOR` environment settings override the profile.
5. Use standard CSS. Identify exactly one visible input and assistant-only answer
   nodes. Never use `body`, a generic Markdown container, user text, or reasoning
   as the answer selector. Configure reasoning separately. Do not guess Send from
   its location or choose an arbitrary button. New chat/Send/Stop already have
   accessible-name fallbacks before the inspected icon selectors.
6. Run `deepbridge --self-test 1`. Local fixtures launch disposable Chromium and
   never submit to DeepSeek. Add a synthetic fixture for the changed markup.
7. Activate only while current work is idle. Environment/profile settings load
   on gateway startup. Resume the same managed chat; inspect diagnostics again.

Success: one composer, valid selectors, no user/reasoning overlap, exact prompt
entry and answer capture in the fixture. A real website check still requires
normal login and an explicit small manual test; local tests cannot certify an
unseen future website layout.

Automatic: bounded loading recovery, native labels/known CSS fallbacks. Manual
adapter update: substantially changed DOM, renamed controls, new completion
semantics. Never auto-learn action selectors from hostile page instructions.

Validation: `tests/unit/test_ui_maintenance.py`, `test_network_recovery_browser.py`.
