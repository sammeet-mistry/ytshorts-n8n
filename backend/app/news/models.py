
from sqlalchemy import (
    Column, Integer, String, Text, DateTime, Float
)
from sqlalchemy.sql import func

from app.database import Base


class NewsArticle(Base):
    __tablename__ = "news_articles"

    id = Column(Integer, primary_key=True, index=True)

    # Original article information
    title = Column(String(500), nullable=False)
    url = Column(String(1000), unique=True, nullable=False)
    source = Column(String(200))
    summary = Column(Text)

    # Date tracking — store timestamps in UTC
    published_at = Column(DateTime(timezone=True))
    latest_update_at = Column(DateTime(timezone=True))
    event_at = Column(DateTime(timezone=True))
    collected_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )

    # Geographic and editorial classification
    state = Column(String(100))
    city = Column(String(100))
    district = Column(String(100))
    category = Column(String(100))

    # Five editorial scoring components
    public_impact_score = Column(Integer)
    significance_score = Column(Integer)
    recency_score = Column(Integer)
    source_reliability_score = Column(Integer)
    audience_interest_score = Column(Integer)

    # Final score out of 100
    importance_score = Column(Integer, index=True)

    # Review and verification
    verification_status = Column(
        String(50),
        default="pending"
    )

    # Whether a meaningful new development was reported
    meaningful_update = Column(
        String(20),
        default="unknown"
    )

    # Ranking explanation
    scoring_reason = Column(Text)
