from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):

    APP_NAME: str = "India in 5 Stories"

    DATABASE_URL: str = "sqlite:///./india5.db"

    OLLAMA_URL: str = "http://127.0.0.1:11434"

    OLLAMA_MODEL: str = "qwen3:4b"

    NEWS_COLLECTION_INTERVAL: int = 30

    MAX_STORIES: int = 5

    VIDEO_WIDTH: int = 1080

    VIDEO_HEIGHT: int = 1920

    VIDEO_FPS: int = 30

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore"
    )


settings = Settings()