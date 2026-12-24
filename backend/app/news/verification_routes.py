
import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_database
from app.news.models import NewsArticle
from app.news.verification import analyze_news_articles


router = APIRouter(
    prefix="/verification",
    tags=["News Verification"]
)


def parse_json_list(value):
    """Safely parse a JSON list stored in the database."""
    if not value:
        return []

    try:
        parsed = json.loads(value)
        return parsed if isinstance(parsed, list) else []
    except (json.JSONDecodeError, TypeError):
        return []


# --------------------------------------------------
# ANALYZE EVENTS AND SOURCE CORROBORATION
# --------------------------------------------------

@router.post("/analyze")
def analyze_events(db: Session = Depends(get_database)):
    try:
        result = analyze_news_articles(db)

        return {
            "status": "success",
            "message": "Automated event verification completed.",
            **result
        }

    except Exception as error:
        db.rollback()

        raise HTTPException(
            status_code=500,
            detail=f"Event analysis failed: {str(error)}"
        )


# --------------------------------------------------
# GET ALL EVENT GROUPS
# --------------------------------------------------

@router.get("/groups")
def get_event_groups(db: Session = Depends(get_database)):

    articles = (
        db.query(NewsArticle)
        .filter(
            NewsArticle.event_fingerprint.isnot(None)
        )
        .order_by(
            NewsArticle.event_fingerprint,
            NewsArticle.id
        )
        .all()
    )

    groups = {}

    for article in articles:

        fingerprint = article.event_fingerprint

        if fingerprint not in groups:
            groups[fingerprint] = {
                "event_fingerprint": fingerprint,
                "canonical_article_id": None,
                "title": None,
                "state": article.state,
                "city": article.city,
                "category": article.category,
                "event_date": (
                    article.event_date.isoformat()
                    if article.event_date else None
                ),
                "source_count": article.corroborating_source_count or 0,
                "sources": parse_json_list(
                    article.corroborating_sources
                ),
                "publisher_domains": [],
                "verification_status": article.verification_status,
                "verification_notes": article.verification_notes,
                "verification_checked_at": (
                    article.verification_checked_at.isoformat()
                    if article.verification_checked_at else None
                ),
                "articles": []
            }

        is_canonical = article.duplicate_of_id is None

        if is_canonical:
            groups[fingerprint]["canonical_article_id"] = article.id
            groups[fingerprint]["title"] = article.title
            groups[fingerprint]["verification_status"] = (
                article.verification_status
            )
            groups[fingerprint]["verification_notes"] = (
                article.verification_notes
            )

        groups[fingerprint]["articles"].append({
            "id": article.id,
            "title": article.title,
            "source": article.source,
            "url": article.url,
            "duplicate_of_id": article.duplicate_of_id,
            "match_score": article.event_match_score,
            "verification_status": article.verification_status,
            "event_date": (
                article.event_date.isoformat()
                if article.event_date else None
            ),
            "event_date_evidence": article.event_date_evidence,
            "extraction_confidence": article.extraction_confidence
        })

    return {
        "total_event_groups": len(groups),
        "groups": list(groups.values())
    }


# --------------------------------------------------
# GET AUTOMATICALLY VERIFIED EVENTS
# --------------------------------------------------

@router.get("/candidates")
def get_verification_candidates(
    status: str = "all",
    db: Session = Depends(get_database)
):
    allowed_statuses = {
        "all",
        "auto_verified",
        "verified",  # Legacy status, retained until re-analysis.
        "needs_more_evidence"
    }

    if status not in allowed_statuses:
        raise HTTPException(
            status_code=400,
            detail=(
                "Invalid status. Use all, auto_verified, "
                "or needs_more_evidence."
            )
        )

    query = (
        db.query(NewsArticle)
        .filter(
            NewsArticle.duplicate_of_id.is_(None)
        )
    )

    if status != "all":
        query = query.filter(
            NewsArticle.verification_status == status
        )
    else:
        query = query.filter(
            NewsArticle.verification_status.in_([
                "auto_verified",
                "verified",  # Backward compatibility for existing database rows.
                "needs_more_evidence"
            ])
        )

    articles = (
        query
        .order_by(
            NewsArticle.importance_score.desc(),
            NewsArticle.id.desc()
        )
        .all()
    )

    return {
        "total": len(articles),
        "filter": status,
        "candidates": [
            {
                "id": article.id,
                "title": article.title,
                "url": article.url,
                "source": article.source,
                "state": article.state,
                "city": article.city,
                "district": article.district,
                "category": article.category,
                "event_date": (
                    article.event_date.isoformat()
                    if article.event_date else None
                ),
                "event_date_evidence": article.event_date_evidence,
                "extraction_confidence": article.extraction_confidence,
                "importance_score": article.importance_score,
                "source_count": article.corroborating_source_count or 0,
                "sources": parse_json_list(
                    article.corroborating_sources
                ),
                "verification_status": article.verification_status,
                "verification_notes": article.verification_notes,
                "verification_checked_at": (
                    article.verification_checked_at.isoformat()
                    if article.verification_checked_at else None
                )
            }
            for article in articles
        ]
    }


# --------------------------------------------------
# GET DUPLICATE ARTICLES
# --------------------------------------------------

@router.get("/duplicates")
def get_duplicate_articles(db: Session = Depends(get_database)):

    articles = (
        db.query(NewsArticle)
        .filter(
            NewsArticle.verification_status == "duplicate",
            NewsArticle.duplicate_of_id.isnot(None)
        )
        .order_by(NewsArticle.id.desc())
        .all()
    )

    return {
        "total": len(articles),
        "duplicates": [
            {
                "id": article.id,
                "title": article.title,
                "source": article.source,
                "url": article.url,
                "duplicate_of_id": article.duplicate_of_id,
                "event_fingerprint": article.event_fingerprint,
                "match_score": article.event_match_score
            }
            for article in articles
        ]
    }
