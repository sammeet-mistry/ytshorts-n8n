
from datetime import datetime, date, time
from typing import Optional

from sqlalchemy import (
    Integer,
    String,
    Text,
    DateTime,
    Date,
    Time,
    Float,
    ForeignKey,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class NewsArticle(Base):
    __tablename__ = "news_articles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    url: Mapped[str] = mapped_column(String(1000), unique=True, nullable=False, index=True)
    source: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    published_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    latest_update_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    collected_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    event_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    event_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    event_time: Mapped[Optional[time]] = mapped_column(Time, nullable=True)
    event_timezone: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    event_date_evidence: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    event_time_evidence: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    state: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    # Geographic classification and review audit fields.
    geo_scope: Mapped[str] = mapped_column(String(30), default="unknown", nullable=False)
    detected_states: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    ai_state: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    location_status: Mapped[str] = mapped_column(String(30), default="pending", nullable=False)
    location_source: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    location_reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    location_review_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    city: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    district: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    category: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    public_impact_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    significance_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    recency_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    source_reliability_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    audience_interest_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    importance_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    scoring_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    verification_status: Mapped[str] = mapped_column(
        String(30), default="pending", nullable=False
    )
    meaningful_update: Mapped[str] = mapped_column(
        String(30), default="unknown", nullable=False
    )

    event_description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    location_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    extraction_confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    extraction_status: Mapped[str] = mapped_column(
        String(20), default="pending", nullable=False
    )

    event_fingerprint: Mapped[Optional[str]] = mapped_column(
        String(64), nullable=True, index=True
    )
    duplicate_of_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("news_articles.id"), nullable=True
    )
    event_match_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    corroborating_sources: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    corroborating_source_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    verification_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    verification_checked_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True
    )


class Episode(Base):
    __tablename__ = "episodes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    edition_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    title: Mapped[str] = mapped_column(
        String(200), default="Publicnewsbrief.com", nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(30), default="draft", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    stories: Mapped[list["EpisodeStory"]] = relationship(
        back_populates="episode",
        cascade="all, delete-orphan",
        order_by="EpisodeStory.position",
    )


class EpisodeStory(Base):
    __tablename__ = "episode_stories"

    __table_args__ = (
        UniqueConstraint("episode_id", "article_id", name="uq_episode_article"),
        UniqueConstraint("episode_id", "position", name="uq_episode_position"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    episode_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("episodes.id", ondelete="CASCADE"), nullable=False
    )
    article_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("news_articles.id"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)

    episode: Mapped["Episode"] = relationship(back_populates="stories")
    article: Mapped["NewsArticle"] = relationship()


class StoryScript(Base):
    __tablename__ = "story_scripts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    episode_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("episodes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    article_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("news_articles.id"),
        nullable=False,
        index=True,
    )
    script_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    episode: Mapped["Episode"] = relationship()
    article: Mapped["NewsArticle"] = relationship()
