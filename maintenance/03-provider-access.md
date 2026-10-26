# 3. Login, CAPTCHA and provider restrictions

Owner: `app/deepseek/challenges.py`, `controls.js`, `app/cli/login.py`,
`login_diagnostics.py`, `app/service.py` (account-wide submission pacing).

Symptoms: `authentication_required`, `service_challenge`, HTTP 403, account risk,
rate/concurrency limit. These are different from local HTTP 401 (area 10).

1. Run `deepbridge --doctor 3`; it categorizes the provider's existing status.
2. For login/verification, use `deepbridge --login` and complete the website's
   normal process yourself. Login waits must not consume retries or change chats.
   For an account restriction, resolve it with the provider. No local code can
   guarantee acceptance, automatically solve CAPTCHA or override account policy.
3. For rate limits allow cooldown. Verify all agents, search, corrections and
   transfers share the same submission throttle. Do not shorten pacing to hide
   a rate rejection or swap accounts to bypass it.
4. If access works in an ordinary browser but not the dedicated profile, preserve
   both. Use a supported installed browser with a dedicated profile or the
   documented Firefox import; do not delete all browser storage to diagnose it.
5. Inspect only sanitized login diagnostics. Do not collect passwords, OTPs,
   CAPTCHA responses, bearer keys or cookies in a support report.
6. Run `deepbridge --self-test 3`. Add a synthetic visible-control fixture if
   the provider renamed an access dialog; do not match words in user messages.

Success: correct access classification, bounded waits/cooldowns, automatic resume
after normal verification, no hidden resends or repeated creation of chats.
