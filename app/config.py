import json
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    host: str = "127.0.0.1"
    port: int = Field(8000, ge=1, le=65535)
    deepseek_url: str = "https://chat.deepseek.com/"
    browser_profile_dir: Path = Path(".data/browser-profile")
    browser_channel: Literal["chromium", "chrome", "msedge"] = "chromium"
    target_browser_profile_dir: Path = Path(".data/target-browser-profiles")
    browser_headless: bool = True
    deepthink_enabled: bool = True
    browser_workers: int = Field(1, ge=1, le=8)
    min_ready_workers: int = Field(1, ge=1)
    max_pending_requests: int = Field(50, ge=0, le=10000)
    request_timeout_seconds: float = Field(900, gt=0)
    worker_acquire_timeout_seconds: float = Field(900, gt=0)
    page_ready_timeout_seconds: float = Field(20, gt=0)
    network_recovery_attempts: int = Field(2, ge=0, le=4)
    network_retry_delay_seconds: float = Field(2, ge=0, le=30)
    network_response_grace_seconds: float = Field(120, ge=0, le=600)
    prompt_fill_timeout_seconds: float = Field(60, gt=0, le=300)
    ui_message_max_chars: int = Field(48000, ge=2048, le=900000)
    ui_message_max_bytes: int = Field(64000, ge=4096, le=2000000)
    context_transfer_dir: Path = Path(".data/context-transfers")
    first_content_timeout_seconds: float = Field(120, gt=0)
    generation_timeout_seconds: float = Field(840, gt=0)
    generation_idle_timeout_seconds: float = Field(120, gt=0)
    observer_reconcile_interval_seconds: float = Field(10, ge=0.02, le=60)
    observer_reconcile_timeout_seconds: float = Field(2, gt=0, le=10)
    stream_heartbeat_seconds: float = Field(10, gt=0, le=60)
    harness_stream_final_content: bool = False
    harness_response_retries: int = Field(2, ge=0, le=2)
    message_frequency_retries: int = Field(2, ge=0, le=3)
    message_frequency_cooldown_seconds: float = Field(15, gt=0, le=300)
    message_frequency_max_cooldown_seconds: float = Field(120, gt=0, le=600)
    submission_interval_seconds: float = Field(1, ge=0, le=30)
    submission_burst_size: int = Field(6, ge=0, le=100)
    submission_burst_pause_seconds: float = Field(45, ge=0, le=600)
    submission_recovery_interval_seconds: float = Field(10, ge=0, le=120)
    submission_recovery_seconds: float = Field(300, ge=0, le=3600)
    shutdown_timeout_seconds: float = Field(10, gt=0)
    watchdog_interval_seconds: float = Field(30, ge=5)
    response_stable_ms: int = Field(250, ge=0, le=2000)
    response_completion_confirm_ms: int = Field(1000, ge=250, le=10000)
    block_images: bool = False
    block_media: bool = True
    block_fonts: bool = False
    local_api_key: SecretStr = SecretStr("")
    debug_browser: bool = False
    debug_screenshots: bool = False
    log_level: str = "INFO"
    ui_selector_profile: Path | None = None
    input_selector: str = ""
    assistant_selector: str = ""
    reasoning_selector: str = ""
    deepthink_selector: str = ""
    search_selector: str = ""
    search_sources_selector: str = ""
    new_chat_selector: str = ""
    send_selector: str = ""
    stop_selector: str = ""
    finished_selector: str = ""

    conversation_cache_size: int = Field(1000, ge=1)
    hybrid_chat_enabled: bool = True
    hybrid_chat_reuse_until_failure: bool = True
    hybrid_chat_cache_size: int = Field(64, ge=1, le=512)
    hybrid_chat_max_chars: int = Field(900000, ge=1024, le=2000000)
    hybrid_chat_max_turns: int = Field(0, ge=0, le=10000)
    hybrid_chat_idle_seconds: float = Field(0, ge=0, le=86400)
    max_prompt_chars: int = Field(900000, ge=1)
    context_budget_bytes: int = Field(900000, ge=1024, le=8000000)
    context_handoff_fraction: float = Field(1, ge=0.5, le=1)
    context_policy: Literal["verbatim", "archive"] = "verbatim"
    max_response_chars: int = Field(200000, ge=1)
    max_reasoning_chars: int = Field(200000, ge=1)
    max_request_bytes: int = Field(8388608, ge=1024, le=16777216)
    max_http_requests: int = Field(64, ge=1, le=1024)
    request_body_timeout_seconds: float = Field(10, gt=0, le=120)
    min_disk_free_mib: int = Field(256, ge=1)

    @field_validator("ui_selector_profile", mode="before")
    @classmethod
    def empty_selector_profile(cls, value):
        return None if value == "" else value

    @property
    def browser_profile_path(self) -> Path:
        # Keep each browser's local login separate. Never migrate or open the
        # user's ordinary Chrome/Edge profile, or silently reuse another channel.
        base = self.browser_profile_dir
        if self.browser_channel == "chromium":
            return base
        return base.with_name(base.name + "-" + self.browser_channel)

    @model_validator(mode="after")
    def validate_configuration(self) -> "Settings":
        if self.ui_selector_profile is not None:
            from app.deepseek.selectors import PROFILE_FIELDS

            path = self.ui_selector_profile
            try:
                with path.open("rb") as stream:
                    raw = stream.read(32769)
                if len(raw) > 32768:
                    raise ValueError("oversized")
                profile = json.loads(raw)
            except (OSError, ValueError, UnicodeError, RecursionError):
                raise ValueError("UI selector profile must be readable JSON up to 32 KiB") from None
            if (
                not isinstance(profile, dict)
                or type(profile.get("schema_version")) is not int
                or profile.get("schema_version") != 1
                or set(profile) != {"schema_version", "selectors"}
                or not isinstance(profile["selectors"], dict)
                or set(profile["selectors"]) - PROFILE_FIELDS
            ):
                raise ValueError("UI selector profile must use schema 1 and known selector names")
            for name, value in profile["selectors"].items():
                if not isinstance(value, str) or not value.strip() or len(value) > 4096:
                    raise ValueError(
                        "UI profile selectors must be nonempty strings up to 4096 chars"
                    )
                # Explicit environment/constructor overrides take priority over the file.
                if not getattr(self, name):
                    setattr(self, name, value)
        if self.min_ready_workers > self.browser_workers:
            raise ValueError("MIN_READY_WORKERS cannot exceed BROWSER_WORKERS")
        if self.message_frequency_max_cooldown_seconds < self.message_frequency_cooldown_seconds:
            raise ValueError("Maximum message-frequency cooldown cannot be below its base")
        if self.deepseek_url != "https://chat.deepseek.com/":
            raise ValueError("DEEPSEEK_URL must be the official HTTPS chat origin")
        if self.log_level.upper() not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("Invalid LOG_LEVEL")
        return self
