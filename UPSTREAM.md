# Upstream dependencies and attribution

DeepBridge Harness is this repository's product name and owned integration.
Its bridge identity, browser title and welcome screen are supplied by
`harness/branding/`; the native conversation, Trajectory, permission and mode
controls continue to be provided by the pinned SDK.

The underlying SDK is [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness),
installed as `@deepseek-ai/dsh@0.1.5-rc.3`. Its original MIT license, package
metadata, copyright notices and technical identifiers remain intact. DeepBridge
does not edit the installed SDK to rename its authors or published packages.

The model gateway currently automates the normally authenticated provider
website at `https://chat.deepseek.com`. Renaming the local application does not
rename that external service, its accounts, APIs or network origins. Login,
verification, access restrictions and provider terms still apply normally.

Compatibility identifiers such as `deepseek-ui-harness`, `@deepseek-ai/*`,
legacy configuration keys and stored session formats are retained so existing
chats and installations continue to work. Display branding does not rewrite
user messages, prompts, tool outputs or archived evidence.

Bundled skills retain their own attribution and licenses; see [SKILLS.md](SKILLS.md)
and the attribution resources distributed with those modules.
