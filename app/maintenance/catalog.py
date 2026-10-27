"""Explicit ownership/test map. Self-tests never accept a command from page content."""

AREAS = {
    1: (
        "website-ui",
        "Website controls",
        "01-website-ui.md",
        ("test_ui_maintenance.py", "test_network_recovery_browser.py"),
    ),
    2: (
        "response-capture",
        "Thinking and response capture",
        "02-response-capture.md",
        ("test_observer_recovery.py", "test_reasoning.py", "test_incremental_tail_browser.py"),
    ),
    3: (
        "provider-access",
        "Login and provider restrictions",
        "03-provider-access.md",
        ("test_login.py", "test_login_diagnostics.py", "test_frequency_recovery.py"),
    ),
    4: (
        "harness-sdk",
        "Harness compatibility",
        "04-harness-sdk.md",
        (
            "test_deepbridge.py",
            "test_harness_checker.py",
            "test_recovery_notices.py",
            "test_operations.py",
            "test_safe_updates.py",
            "test_recovery_workbench.py",
            "test_skill_readiness.py",
        ),
    ),
    5: (
        "tool-contract",
        "Tool response contract",
        "05-tool-contract.md",
        ("test_harness.py", "test_protocol.py", "test_content_stream.py"),
    ),
    6: (
        "browser-runtime",
        "Browser and dependencies",
        "06-browser-runtime.md",
        (
            "test_launcher.py",
            "test_recovery.py",
            "test_browser_pipeline.py",
            "test_offline_rehearsal.py",
        ),
    ),
    7: (
        "wsl-transport",
        "Windows and WSL transport",
        "07-wsl-transport.md",
        ("test_wsl_bridge.py", "test_deepbridge.py", "test_http_disconnect.py"),
    ),
    8: (
        "chat-continuity",
        "Continuity and multipart transfers",
        "08-chat-continuity.md",
        (
            "test_restart_checkpoint.py",
            "test_delivery_checkpoint.py",
            "test_context_transfer.py",
            "test_context_budget.py",
            "test_reasoning_integrity.py",
            "test_reasoning_benchmark.py",
            "test_sticky_chat.py",
            "test_search_reuse.py",
        ),
    ),
    9: (
        "target-browser",
        "Target identities and applications",
        "09-target-browser.md",
        (
            "test_target_auth_isolation.py",
            "test_target_identities.py",
            "test_target_recovery.py",
            "test_target_spa.py",
            "test_target_workflow.py",
            "test_web_audit_queue.py",
            "test_web_audit_recon.py",
            "test_web_audit_runner.py",
            "test_web_audit_surface.py",
            "test_web_audit_recipes.py",
            "test_web_audit_identities.py",
            "test_web_audit_verification.py",
            "test_web_audit_coverage.py",
            "test_web_audit_benchmark.py",
            "test_web_audit_api.py",
            "test_web_audit_rendering.py",
            "test_extraction_integrity.py",
            "test_shared_budgets.py",
            "test_retest_workbench.py",
        ),
    ),
    10: (
        "configuration",
        "Configuration and local authentication",
        "10-configuration.md",
        ("test_api.py", "test_files.py", "test_ui_maintenance.py"),
    ),
    11: (
        "storage",
        "Storage and resources",
        "11-storage.md",
        (
            "test_storage_export.py",
            "test_chat_cleanup.py",
            "test_soak_resources.py",
            "test_production.py",
        ),
    ),
    12: (
        "skills-import",
        "Skills and session import",
        "12-skills-import.md",
        (
            "test_skill_library.py",
            "test_skill_readiness.py",
            "test_security_skill_imports.py",
            "test_firefox_session.py",
            "test_firefox_profiles.py",
        ),
    ),
}


def area(value):
    try:
        number = int(value)
        if number in AREAS:
            return number
    except (ValueError, TypeError):
        pass
    raise ValueError("Maintenance area must be a number from 1 to 12")


def test_paths(root, number):
    paths = []
    for name in AREAS[number][3]:
        path = root / "tests/unit" / name
        if (
            path.is_symlink()
            or not path.is_file()
            or path.resolve().parent != (root / "tests/unit").resolve()
        ):
            raise ValueError("A registered maintenance test is missing or unsafe")
        paths.append(str(path))
    return paths
