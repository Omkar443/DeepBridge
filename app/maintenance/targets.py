"""Count-only target inventory. Login completion never proves authentication."""


def target_summary(browser):
    sessions = list(browser.sessions.values())
    return {
        "schema_version": 1,
        "sessions": len(sessions),
        "live_browsers": sum(not item.context_closed for item in sessions),
        "login_pending": sum(item.login_state == "pending" for item in sessions),
        "active_actions": sum(item.active_action_id is not None for item in sessions),
        "authentication_evidence_required": True,
    }
