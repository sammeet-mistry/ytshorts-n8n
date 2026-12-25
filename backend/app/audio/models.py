from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class StoryAudio(Base):
    __tablename__ = "story_audio"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    episode_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("episodes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    article_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("news_articles.id"), nullable=False, index=True
    )
    script_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("story_scripts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    provider: Mapped[str] = mapped_column(String(40), nullable=False, default="sarvam")
    model: Mapped[str] = mapped_column(String(80), nullable=False)
    speaker: Mapped[str] = mapped_column(String(120), nullable=False)
    pace: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    pitch: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    loudness: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    temperature: Mapped[float] = mapped_column(Float, nullable=False, default=0.6)
    script_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    language_code: Mapped[str] = mapped_column(String(20), nullable=False, default="en-IN")
    audio_format: Mapped[str] = mapped_column(String(12), nullable=False, default="wav")
    audio_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    file_size_bytes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    duration_seconds: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="generating")
    is_approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    script_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    request_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
