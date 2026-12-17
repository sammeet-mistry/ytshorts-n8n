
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


# --------------------------------------------------
# ANALYZE EVENTS AND SOURCE CORROBORATION
# --------------------------------------------------

@router.post("/analyze")
def analyze_events(db: Session = Depends(get_database)):

    try:

        result = analyze_news_articles(db)

        return {
            "status": "success",
            "message": "Event analysis completed.",
            **result
        }

    except Exception as error:

        db.rollback()

        raise HTTPException(
            status_code=500,
            detail=f"Event analysis failed: {str(error)}"
        )


# --------------------------------------------------
# GET EVENT GROUPS
# --------------------------------------------------

@router.get("/groups")
def get_event_groups(
    db: Session = Depends(get_database)
):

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
                "source_count": article.corroborating_source_count,
                "sources": json.loads(
                    article.corroborating_sources or "[]"
                ),
                "verification_status": article.verification_status,
                "articles": []
            }

        is_canonical = article.duplicate_of_id is None

        if is_canonical:

            groups[fingerprint]["canonical_article_id"] = article.id
            groups[fingerprint]["title"] = article.title

        groups[fingerprint]["articles"].append({
            "id": article.id,
            "title": article.title,
            "source": article.source,
            "url": article.url,
            "duplicate_of_id": article.duplicate_of_id,
            "match_score": article.event_match_score
        })

    return {
        "total_event_groups": len(groups),
        "groups": list(groups.values())
    }


# --------------------------------------------------
# GET CORROBORATION CANDIDATES
# --------------------------------------------------

@router.get("/candidates")
def get_corroboration_candidates(
    db: Session = Depends(get_database)
):

    articles = (
        db.query(NewsArticle)
        .filter(
            NewsArticle.verification_status
            == "candidate_corroborated",
            NewsArticle.duplicate_of_id.is_(None)
        )
        .order_by(
            NewsArticle.importance_score.desc()
        )
        .all()
    )

    return [
        {
            "id": article.id,
            "title": article.title,
            "state": article.state,
            "city": article.city,
            "category": article.category,
            "importance_score": article.importance_score,
            "source_count": article.corroborating_source_count,
            "sources": json.loads(
                article.corroborating_sources or "[]"
            ),
            "verification_status": article.verification_status,
            "verification_notes": article.verification_notes
        }
        for article in articles
    ]
