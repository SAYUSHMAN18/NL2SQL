from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Application
    app_name: str = "nl2sql"
    app_version: str = "0.1.0"
    environment: str = "development"

    # LLM
    # Groq is the default for the current Weekend 1 implementation.
    # Gemini and Bedrock remain available through the provider switch.
    llm_provider: str = "groq"
    gemini_api_key: str = ""
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"

    aws_region: str = "ap-south-1"
    bedrock_model_id: str = ""

    # Database
    database_url_app: str = (
        "postgresql://postgres:postgres@127.0.0.1:5433/retail"
    )
    database_url_reader: str = (
        "postgresql://nl2sql_reader:changeme@127.0.0.1:5433/retail"
    )

    # Redis
    redis_url: str = "redis://127.0.0.1:6379/0"

    # Pipeline
    max_rows: int = 500
    statement_timeout_ms: int = 8000
    max_retries: int = 2
    max_joins: int = 6

    # LLM request pacing. 2.1 seconds is a conservative 28-29 RPM ceiling.
    llm_min_interval_seconds: float = 2.1

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
