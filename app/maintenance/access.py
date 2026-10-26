"""Keep provider decisions distinct from local configuration/transport faults."""

ACCESS = {
    "authentication_required": "normal_login_required",
    "service_challenge": "normal_verification_required",
    "upstream_access_denied": "provider_access_denied",
    "rate_limited": "provider_cooldown",
    "concurrency_limited": "provider_cooldown",
    "upstream_unavailable": "provider_unavailable",
}


def access_state(error):
    return ACCESS.get(error) if isinstance(error, str) else None
