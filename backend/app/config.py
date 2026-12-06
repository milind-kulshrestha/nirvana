"""Application configuration."""

import os
from dotenv import load_dotenv

load_dotenv()

# Import config_manager lazily to avoid circular imports
_config_manager = None


def _get_config_manager():
    global _config_manager
    if _config_manager is None:
        from app.lib.config_manager import config_manager

        _config_manager = config_manager
    return _config_manager


class Settings:
    """Application settings.

    Priority: environment variables > config.json > defaults.
    """

    # App
    DEBUG: bool = os.getenv("DEBUG", "false").lower() == "true"
    SECRET_KEY: str = os.getenv("SECRET_KEY", "dev-secret-key-change-in-production")
    SINGLE_USER_MODE: bool = os.getenv("SINGLE_USER_MODE", "false").lower() == "true"

    # Database
    _sqlite_url = "sqlite:///" + os.path.join(
        os.path.expanduser("~"), ".nirvana", "nirvana.db"
    )

    @property
    def DATABASE_URL(self) -> str:
        explicit = os.getenv("DATABASE_URL")
        if self.SINGLE_USER_MODE and (
            not explicit or explicit.startswith("postgresql")
        ):
            return self._sqlite_url
        return explicit or self._sqlite_url

    @property
    def is_sqlite(self) -> bool:
        return self.DATABASE_URL.startswith("sqlite")

    # Anthropic - env var overrides config.json
    @property
    def ANTHROPIC_API_KEY(self) -> str:
        env_val = os.getenv("ANTHROPIC_API_KEY")
        if env_val:
            return env_val
        return _get_config_manager().get("anthropic_api_key", "")

    @property
    def OPENAI_API_KEY(self) -> str:
        return os.getenv("OPENAI_API_KEY") or _get_config_manager().get(
            "openai_api_key", ""
        )

    @property
    def GOOGLE_API_KEY(self) -> str:
        return os.getenv("GOOGLE_API_KEY") or _get_config_manager().get(
            "google_api_key", ""
        )

    @property
    def GROQ_API_KEY(self) -> str:
        return os.getenv("GROQ_API_KEY") or _get_config_manager().get(
            "groq_api_key", ""
        )

    @property
    def EXA_API_KEY(self) -> str:
        return os.getenv("EXA_API_KEY") or _get_config_manager().get("exa_api_key", "")

    @property
    def FRED_API_KEY(self) -> str:
        return os.getenv("FRED_API_KEY") or _get_config_manager().get(
            "fred_api_key", ""
        )

    @property
    def MARKET_INTERNALS_JSON(self) -> str:
        """Env override for the regime composite config (JSON string, #181)."""
        return os.getenv("NIRVANA_MARKET_INTERNALS", "")

    @property
    def KALSHI_API_KEY_ID(self) -> str:
        return os.getenv("KALSHI_API_KEY_ID") or _get_config_manager().get(
            "kalshi_api_key_id", ""
        )

    @property
    def KALSHI_PRIVATE_KEY_PEM(self) -> str:
        return os.getenv("KALSHI_PRIVATE_KEY_PEM") or _get_config_manager().get(
            "kalshi_private_key_pem", ""
        )

    @property
    def OPENROUTER_API_KEY(self) -> str:
        return os.getenv("OPENROUTER_API_KEY") or _get_config_manager().get(
            "openrouter_api_key", ""
        )

    @property
    def DEFAULT_MODEL(self) -> str:
        return os.getenv("DEFAULT_MODEL") or _get_config_manager().get(
            "default_model", "openrouter/anthropic/claude-sonnet-4.6"
        )

    @property
    def LLM_CONNECTION_TIMEOUT_SECONDS(self) -> float:
        return float(
            os.getenv("LLM_CONNECTION_TIMEOUT_SECONDS")
            or _get_config_manager().get("llm_connection_timeout_seconds", 10.0)
        )

    @property
    def LLM_OVERALL_TIMEOUT_SECONDS(self) -> float:
        return float(
            os.getenv("LLM_OVERALL_TIMEOUT_SECONDS")
            or _get_config_manager().get("llm_overall_timeout_seconds", 600.0)
        )

    @property
    def LLM_STREAM_IDLE_TIMEOUT_SECONDS(self) -> float:
        """Max silence between stream chunks — the real liveness check (#327).

        The overall timeout is only a ceiling; a stream that keeps producing
        tokens must not be cut just for being long (C189).
        """
        return float(
            os.getenv("LLM_STREAM_IDLE_TIMEOUT_SECONDS")
            or _get_config_manager().get("llm_stream_idle_timeout_seconds", 60.0)
        )

    @property
    def LLM_RETRY_COUNT(self) -> int:
        return int(
            os.getenv("LLM_RETRY_COUNT")
            or _get_config_manager().get("llm_retry_count", 2)
        )

    @property
    def LLM_RETRY_BACKOFF_SECONDS(self) -> float:
        return float(
            os.getenv("LLM_RETRY_BACKOFF_SECONDS")
            or _get_config_manager().get("llm_retry_backoff_seconds", 0.5)
        )

    @property
    def LLM_RETRY_MAX_BACKOFF_SECONDS(self) -> float:
        return float(
            os.getenv("LLM_RETRY_MAX_BACKOFF_SECONDS")
            or _get_config_manager().get("llm_retry_max_backoff_seconds", 10.0)
        )

    # CORS
    CORS_ORIGINS: list[str] = os.getenv("CORS_ORIGINS", "http://localhost:5173").split(
        ","
    )


settings = Settings()
