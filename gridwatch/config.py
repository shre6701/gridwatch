"""All settings come from environment variables so nothing secret lives in code."""
import os
from dataclasses import dataclass, field


def _f(name: str, default: float) -> float:
    return float(os.getenv(name, default))


@dataclass(frozen=True)
class Settings:
    db_path: str = field(default_factory=lambda: os.getenv("GRIDWATCH_DB", "gridwatch.db"))
    # Nominal Indian single-phase supply is 230 V. +/-10% is a common limit in state
    # supply codes, but CHECK YOUR STATE'S SUPPLY CODE / SoP REGULATIONS and set these.
    nominal_v: float = field(default_factory=lambda: _f("NOMINAL_V", 230))
    low_v: float = field(default_factory=lambda: _f("LOW_V", 207))
    high_v: float = field(default_factory=lambda: _f("HIGH_V", 253))
    outage_v: float = field(default_factory=lambda: _f("OUTAGE_V", 100))
    # Device sends one reading every READING_INTERVAL_S seconds.
    reading_interval_s: float = field(default_factory=lambda: _f("READING_INTERVAL_S", 60))
    # A gap longer than this means the device was silent (power cut or internet cut).
    gap_s: float = field(default_factory=lambda: _f("GAP_S", 180))
    # Low/high voltage shorter than this is ignored (avoids noise from motor starts etc.).
    min_quality_event_s: float = field(default_factory=lambda: _f("MIN_QUALITY_EVENT_S", 120))
    timezone: str = field(default_factory=lambda: os.getenv("TZ_NAME", "Asia/Kolkata"))
    # NVIDIA hosted API (OpenAI compatible). Leave key empty to use plain templates.
    nvidia_api_key: str = field(default_factory=lambda: os.getenv("NVIDIA_API_KEY", ""))
    nvidia_base_url: str = field(default_factory=lambda: os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1"))
    nvidia_model: str = field(default_factory=lambda: os.getenv("NVIDIA_MODEL", "meta/llama-3.3-70b-instruct"))
    telegram_bot_token: str = field(default_factory=lambda: os.getenv("TELEGRAM_BOT_TOKEN", ""))
    admin_token: str = field(default_factory=lambda: os.getenv("GRIDWATCH_ADMIN_TOKEN", ""))


def get_settings() -> Settings:
    return Settings()
