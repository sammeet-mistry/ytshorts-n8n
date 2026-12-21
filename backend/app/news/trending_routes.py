from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_database
from app.news.models import NewsArticle


router = APIRouter(prefix="/trending", tags=["Trending Intelligence"])


def _utc_naive(value: Optional[datetime]):
    if value is None:
        return None
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def article_trending_metrics(article: NewsArticle, now=None):
    """
    Transparent attention proxy based only on signals currently stored.
    RSS does not expose publisher page views, so views/search/social fields
    deliberately remain null until a verified provider is connected.
    """
    now = now or datetime.utcnow()
    published = _utc_naive(article.published_at)
    updated = _utc_naive(article.latest_update_at)
    timestamps = [item for item in (published, updated) if item is not None]
    latest = max(timestamps) if timestamps else None

    age_hours = max(0.0, (now - latest).total_seconds() / 3600) if latest else None
    recency_score = 30.0 * max(0.0, 1.0 - (age_hours or 24.0) / 24.0)

    coverage_count = max(
        1,
        int(article.corroborating_source_count or 0),
    )
    coverage_score = 25.0 * min(coverage_count / 5.0, 1.0)

    audience_score = 20.0 * min(
        max(int(article.audience_interest_score or 0), 0) / 100.0,
        1.0,
    )
    editorial_score = 15.0 * min(
        max(int(article.importance_score or 0), 0) / 100.0,
        1.0,
    )

    update_score = 0.0
    if updated and published and updated > published and (now - updated).total_seconds() <= 6 * 3600:
        update_score = 10.0

    trend_score = round(
        min(100.0, recency_score + coverage_score + audience_score + editorial_score + update_score),
        1,
    )

    return {
        "trending_score": trend_score,
        "trending_signal": "estimated_proxy",
        "trending_components": {
            "recency": round(recency_score, 1),
            "publisher_coverage": round(coverage_score, 1),
            "audience_interest_model": round(audience_score, 1),
            "editorial_importance": round(editorial_score, 1),
            "recent_update": round(update_score, 1),
        },
        "article_age_hours": round(age_hours, 1) if age_hours is not None else None,
        "publisher_coverage_count": coverage_count,
        "article_views": None,
        "article_views_status": "not_provided_by_rss",
        "search_interest": None,
        "search_interest_status": "provider_not_configured",
        "social_engagement": None,
        "social_engagement_status": "provider_not_configured",
    }


@router.get("/articles")
def get_trending_articles(
    limit: int = Query(default=200, ge=1, le=500),
    db: Session = Depends(get_database),
):
    articles = (
        db.query(NewsArticle)
        .order_by(NewsArticle.collected_at.desc())
        .limit(limit)
        .all()
    )

    now = datetime.utcnow()
    results = []
    for article in articles:
        item = {
            "id": article.id,
            "title": article.title,
            "url": article.url,
            "source": article.source,
            "summary": article.summary,
            "state": article.state,
            "city": article.city,
            "category": article.category,
            "published_at": article.published_at.isoformat() if article.published_at else None,
            "latest_update_at": article.latest_update_at.isoformat() if article.latest_update_at else None,
            "importance_score": article.importance_score,
            "audience_interest_score": article.audience_interest_score,
            "verification_status": article.verification_status,
            "extraction_status": article.extraction_status,
            "corroborating_source_count": article.corroborating_source_count or 0,
        }
        item.update(article_trending_metrics(article, now))
        results.append(item)

    results.sort(key=lambda item: (item["trending_score"], item["importance_score"] or 0), reverse=True)
    return {
        "total": len(results),
        "ranking_type": "estimated_attention_proxy_not_actual_views",
        "articles": results,
        "limitations": [
            "RSS feeds do not normally expose publisher page-view counts.",
            "Search and social metrics are null until a provider is configured.",
            "Trending score is a transparent proxy, not a measured audience count.",
        ],
    }
