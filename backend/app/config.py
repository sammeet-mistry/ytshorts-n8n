from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "India in 5 Stories"

    # SQLite is retained as a local-development fallback only.
    # Set DATABASE_URL to a PostgreSQL URL in staging/production.
    DATABASE_URL: str = "sqlite:///./india5.db"

    OLLAMA_URL: str = "http://127.0.0.1:11434"
    OLLAMA_MODEL: str = "qwen3:4b"

    MAX_STORIES: int = 5
    VIDEO_WIDTH: int = 1080
    VIDEO_HEIGHT: int = 1920
    VIDEO_FPS: int = 30

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
    )


settings = Settings()
