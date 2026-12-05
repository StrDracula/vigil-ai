"""Application configuration loaded from environment variables."""

from functools import lru_cache
from typing import List
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application settings for VIGIL AI."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "VIGIL AI"
    app_env: str = "local"
    app_version: str = "1.0.0"
    evaluation_engine_version: str = "vigil-engine-v1.0.0"
    log_level: str = "INFO"

    mongodb_uri: str = "mongodb://localhost:27017/?replicaSet=rs0"
    mongodb_db_name: str = "vigil_ai"

    backend_host: str = "0.0.0.0"
    backend_port: int = 8000
    cors_origins: str = "http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173"

    pipeline_worker_count: int = 4
    pipeline_queue_max_size: int = 10000
    max_request_body_bytes: int = Field(default=1048576, ge=1)
    max_json_nesting: int = Field(default=64, ge=1, le=256)
    max_transcript_chars: int = Field(default=100000, ge=1)
    max_transcript_turns: int = Field(default=500, ge=1)
    max_policy_regex_length: int = Field(default=512, ge=1, le=4096)
    max_policy_rule_count: int = Field(default=100, ge=1, le=1000)
    policy_regex_timeout_ms: int = Field(default=25, ge=1, le=1000)
    policy_regex_budget_ms: int = Field(default=250, ge=1, le=5000)
    max_search_query_chars: int = Field(default=256, ge=1, le=4096)
    search_query_timeout_ms: int = Field(default=1000, ge=1, le=30000)
    max_csv_export_rows: int = Field(default=20000, ge=1, le=100000)
    seed_sample_data: bool = True
    seed_conversation_count: int = 180

    risk_threshold_warning: float = 20.0
    risk_threshold_flagged: float = 60.0

    # Authentication & RBAC (override via environment variables; never hardcode prod secrets)
    auth_secret_key: str = ""
    auth_token_ttl_seconds: int = 28800
    auth_admin_username: str = "admin"
    auth_admin_password: str = ""
    auth_viewer_username: str = "viewer"
    auth_viewer_password: str = ""

    @property
    def cors_origins_list(self) -> List[str]:
        """Parse comma-separated CORS origins."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return cached settings singleton."""
    return Settings()
