from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # LLM Providers
    GROQ_API_KEY: str = Field(default="", description="Groq API Key")
    CEREBRAS_API_KEY: str = Field(default="", description="Cerebras API Key")
    OPENROUTER_API_KEY: str = Field(default="", description="OpenRouter API Key")

    # Infrastructure
    QDRANT_URL: str = Field(default="http://qdrant:6333")
    REDIS_URL: str = Field(default="redis://redis:6379/0")
    DATABASE_URL: str = Field(default="sqlite+aiosqlite:///./data/app.db")

    # App Config
    JWT_SECRET: str = Field(default="super_secret_jwt_key_change_in_production")
    LOG_LEVEL: str = Field(default="info")
    DATA_DIR: str = Field(default="/app/data")

    # Models — EMBEDDING_DIM must match the chosen EMBEDDING_MODEL.
    # bge-small-* → 384; bge-base-* / bge-large-* → 768 / 1024. Keep these
    # two fields adjacent and reviewed together (M9).
    EMBEDDING_MODEL: str = Field(default="BAAI/bge-small-en-v1.5")
    EMBEDDING_DIM: int = Field(default=384)
    RERANKER_MODEL: str = Field(default="BAAI/bge-reranker-base")

    # Speech-to-Text
    GROQ_STT_MODEL: str = "whisper-large-v3"
    FASTER_WHISPER_MODEL: str = "base.en"
    STT_MAX_AUDIO_BYTES: int = 25 * 1024 * 1024
    STT_MAX_DURATION_S: float = 300.0
    STT_MIN_DURATION_S: float = 0.5
    STT_SILENCE_THRESHOLD_DB: float = -50.0

    # OCR
    OCR_CONFIDENCE_THRESHOLD: float = 0.75
    OCR_VISION_ENABLED: bool = True
    OCR_VISION_MODE: str = "fallback"  # "fallback" | "always" | "never"
    OCR_MAX_IMAGE_PAGES: int = 50
    GROQ_VISION_MODEL: str = "qwen/qwen3.8-27b"

    # Reports
    REPORTS_DIR: str = "reports"
    REPORT_RETENTION_DAYS: int = 7
    REPORT_MAX_SECTIONS: int = 12
    REPORT_MAX_PAGES: int = 100


settings = Settings()
