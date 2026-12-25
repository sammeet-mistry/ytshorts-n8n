from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parent


class Settings(BaseSettings):
    APP_NAME: str = "publicnewsbrief.com"
    DATABASE_URL: str = "sqlite:///./india5.db"

    OLLAMA_URL: str = "http://127.0.0.1:11434"
    OLLAMA_MODEL: str = "qwen3:4b"
    YOUTUBE_API_KEY: str = ""
    SARVAM_API_KEY: str = ""

    MAX_STORIES: int = 5
    VIDEO_WIDTH: int = 1080
    VIDEO_HEIGHT: int = 1920
    VIDEO_FPS: int = 30

    # Resolve .env relative to this file, not the shell's working directory.
    # Real environment variables still take precedence over values in .env.
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
