"""Runtime configuration, read from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INVENTORY = _REPO_ROOT / "data" / "inventory.json"
# Local-dev key file; generated on first start and git-ignored.
DEFAULT_API_KEY_FILE = _REPO_ROOT / "backend" / ".api_key"


def _int_env(name: str, default: int, minimum: int = 1) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from exc
    if value < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {value}")
    return value


def _bool_env(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    inventory_path: str
    database_url: str
    max_workers: int = 4
    cors_origins: list[str] = field(default_factory=list)
    # Scans that may run at once; more are rejected with 429.
    max_concurrent_scans: int = 2
    # API key for endpoints that start scans. If empty, it is read from (or
    # generated into) api_key_file. There is no "auth disabled" mode.
    api_key: str = ""
    api_key_file: str = str(DEFAULT_API_KEY_FILE)
    enable_docs: bool = True
    # Oldest finished scans (and their findings) beyond this count are deleted.
    max_scans_retained: int = 500
    # Largest request body accepted (bytes). POST /api/scans needs only a few hundred.
    max_body_bytes: int = 16 * 1024

    @classmethod
    def from_env(cls) -> Settings:
        origins = os.environ.get("CORS_ORIGINS", "http://localhost:3000,http://localhost:5173")
        return cls(
            inventory_path=os.environ.get("INVENTORY_PATH", str(DEFAULT_INVENTORY)),
            database_url=os.environ.get("DATABASE_URL", "sqlite:///./gauntlet.db"),
            max_workers=_int_env("MAX_WORKERS", 4),
            cors_origins=[o.strip() for o in origins.split(",") if o.strip()],
            max_concurrent_scans=_int_env("MAX_CONCURRENT_SCANS", 2),
            api_key=os.environ.get("API_KEY", "").strip(),
            api_key_file=os.environ.get("API_KEY_FILE", str(DEFAULT_API_KEY_FILE)),
            enable_docs=_bool_env("ENABLE_DOCS", True),
            max_scans_retained=_int_env("MAX_SCANS_RETAINED", 500),
            max_body_bytes=_int_env("MAX_BODY_BYTES", 16 * 1024, minimum=1024),
        )
