import os
from dataclasses import dataclass, field
from math import isfinite
from pathlib import Path

from dotenv import load_dotenv


def load_environment() -> None:
    load_dotenv(Path(__file__).resolve().parents[3] / ".env")


@dataclass(frozen=True, slots=True)
class Settings:
    mongodb_uri: str = field(repr=False)
    mongodb_db_name: str
    jwt_secret_key: str = field(repr=False)
    integration_secret: str = field(repr=False)
    enable_demo_auth: bool
    enable_api_docs: bool
    cors_allowed_origins: tuple[str, ...]
    n8n_outbound_webhook_url: str = field(default="", repr=False)
    n8n_external_projects: tuple[str, ...] = ()
    syncpulse_app_url: str = ""
    syncpulse_web_url: str = ""
    demo_access_code: str = field(default="", repr=False)

    @classmethod
    def from_environment(cls) -> "Settings":
        load_environment()
        return cls(
            mongodb_uri=os.getenv("MONGODB_URI", ""),
            mongodb_db_name=os.getenv("MONGODB_DB_NAME", "syncpulse_dev"),
            jwt_secret_key=os.getenv("JWT_SECRET_KEY", ""),
            integration_secret=os.getenv("N8N_INTEGRATION_SECRET", ""),
            enable_demo_auth=os.getenv("ENABLE_DEMO_AUTH", "").lower() == "true",
            enable_api_docs=os.getenv("ENABLE_API_DOCS", "").lower() == "true",
            n8n_outbound_webhook_url=os.getenv("N8N_OUTBOUND_WEBHOOK_URL", ""),
            n8n_external_projects=tuple(
                name.strip() for name in os.getenv("N8N_EXTERNAL_PROJECTS", "").split(",") if name.strip()
            ),
            syncpulse_app_url=os.getenv("SYNCPULSE_APP_URL", "").rstrip("/"),
            syncpulse_web_url=os.getenv("SYNCPULSE_WEB_URL", "").rstrip("/"),
            demo_access_code=os.getenv("DEMO_ACCESS_CODE", "").strip(),
            cors_allowed_origins=tuple(
                origin.strip()
                for origin in os.getenv("CORS_ALLOWED_ORIGINS", "").split(",")
                if origin.strip()
            ),
        )


@dataclass(frozen=True, slots=True)
class AISettings:
    llm_base_url: str
    llm_api_key: str = field(repr=False)
    extractor_model: str
    judge_model: str
    timeout_seconds: float
    embedding_base_url: str
    embedding_api_key: str = field(repr=False)
    embedding_model: str
    embedding_dimensions: int

    @classmethod
    def from_environment(cls) -> "AISettings":
        load_environment()
        try:
            timeout = float(os.getenv("LLM_TIMEOUT_SECONDS", "60"))
        except ValueError:
            raise ValueError("LLM_TIMEOUT_SECONDS debe ser un número positivo.") from None
        if not isfinite(timeout) or timeout <= 0:
            raise ValueError("LLM_TIMEOUT_SECONDS debe ser un número positivo.")

        try:
            dimensions = int(os.getenv("EMBEDDING_DIMENSIONS", "1024"))
        except ValueError:
            raise ValueError("EMBEDDING_DIMENSIONS debe ser 1024, igual que el índice de Atlas.") from None
        if dimensions != 1024:
            raise ValueError("EMBEDDING_DIMENSIONS debe ser 1024, igual que el índice de Atlas.")

        return cls(
            llm_base_url=os.getenv("LLM_BASE_URL", "http://127.0.0.1:11434/v1"),
            llm_api_key=os.getenv("LLM_API_KEY", ""),
            extractor_model=os.getenv("LLM_MODEL_EXTRACTOR", "qwen2.5:7b"),
            judge_model=os.getenv("LLM_MODEL_JUDGE", "qwen2.5:7b"),
            timeout_seconds=timeout,
            embedding_base_url=os.getenv("EMBEDDING_BASE_URL", "http://127.0.0.1:11434/v1"),
            embedding_api_key=os.getenv("EMBEDDING_API_KEY", ""),
            embedding_model=os.getenv("EMBEDDING_MODEL", "bge-m3"),
            embedding_dimensions=dimensions,
        )
