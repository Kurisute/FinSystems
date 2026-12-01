from __future__ import annotations

import os
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATA_DIR = Path(os.environ.get("FINSYSTEMS_DATA_DIR", str(PROJECT_ROOT / "data")))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(
            str(DEFAULT_DATA_DIR / ".env"),
            str(PROJECT_ROOT / ".env"),
            str(PROJECT_ROOT / "backend" / ".env"),
        ),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "FinSystems"
    data_dir: Path = DEFAULT_DATA_DIR
    duckdb_path: Path = DEFAULT_DATA_DIR / "market.duckdb"
    sqlite_path: Path = DEFAULT_DATA_DIR / "app.sqlite"
    fred_api_key: str = os.getenv("FRED_API_KEY", "")
    quote_poll_interval_sec: int = 5
    hkd_to_cny_default: float = 0.925


settings = Settings()
settings.data_dir.mkdir(parents=True, exist_ok=True)
