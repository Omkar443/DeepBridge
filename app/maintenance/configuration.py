"""Configuration smoke check without dumping settings or validation input values."""


def check_configuration(root):
    try:
        from app.config import Settings
    except ImportError:
        return {"state": "windows_runtime_check_required"}
    try:
        settings = Settings(_env_file=root / ".env")
    except (OSError, ValueError, TypeError):
        return {"state": "configuration_invalid"}
    return {
        "state": "configuration_valid",
        "local_key_configured": bool(settings.local_api_key.get_secret_value()),
        "selector_profile_configured": settings.ui_selector_profile is not None,
    }
