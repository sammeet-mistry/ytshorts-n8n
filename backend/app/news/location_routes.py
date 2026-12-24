import json
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_database
from app.news.models import NewsArticle

router = APIRouter(prefix="/locations", tags=["Location Intelligence"])

INDIAN_STATES = [
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar",
    "Chhattisgarh", "Goa", "Gujarat", "Haryana", "Himachal Pradesh",
    "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh",
    "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland",
    "Odisha", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu",
    "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal",
]
UNION_TERRITORIES = [
    "Andaman and Nicobar Islands", "Chandigarh",
    "Dadra and Nagar Haveli and Daman and Diu", "Delhi",
    "Jammu and Kashmir", "Ladakh", "Lakshadweep", "Puducherry",
]
VALID_SCOPES = {"state", "city", "multi_state", "union_territory", "national", "international", "unknown"}


class LocationReviewUpdate(BaseModel):
    geo_scope: str
    state: Optional[str] = None
    city: Optional[str] = None
    detected_states: list[str] = Field(default_factory=list)
    review_note: Optional[str] = None


def serialize_article(article: NewsArticle):
    try:
        detected_states = json.loads(article.detected_states or "[]")
    except (TypeError, json.JSONDecodeError):
        detected_states = [article.state] if article.state else []

    return {
        "id": article.id,
        "title": article.title,
        "url": article.url,
        "source": article.source,
        "summary": article.summary,
        "state": article.state,
        "city": article.city,
        "district": article.district,
        "geo_scope": article.geo_scope or ("state" if article.state else "unknown"),
        "detected_states": detected_states,
        "ai_state": article.ai_state,
        "location_status": article.location_status or "pending",
        "location_source": article.location_source,
        "location_confidence": article.extraction_confidence,
        "location_evidence": article.location_reason,
        "location_review_note": article.location_review_note,
        "location_reviewed_at": article.location_reviewed_at.isoformat() if article.location_reviewed_at else None,
        "extraction_status": article.extraction_status,
    }


@router.get("/stats")
def get_location_stats(db: Session = Depends(get_database)):
    total = db.query(NewsArticle).count()
    needs_review = db.query(NewsArticle).filter(
        NewsArticle.location_status.in_(["needs_review", "pending"])
    ).count()
    manually_verified = db.query(NewsArticle).filter(
        NewsArticle.location_status == "manually_verified"
    ).count()
    ai_classified = db.query(NewsArticle).filter(
        NewsArticle.location_status == "ai_classified"
    ).count()
    return {
        "total_articles": total,
        "needs_review": needs_review,
        "ai_classified": ai_classified,
        "manually_verified": manually_verified,
    }


@router.get("/review")
def get_location_review_queue(
    status: str = Query(default="needs_review"),
    scope: Optional[str] = None,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_database),
):
    query = db.query(NewsArticle)
    if status == "needs_review":
        query = query.filter(NewsArticle.location_status.in_(["needs_review", "pending"]))
    elif status == "ai_classified":
        query = query.filter(NewsArticle.location_status == "ai_classified")
    elif status == "manually_verified":
        query = query.filter(NewsArticle.location_status == "manually_verified")
    elif status != "all":
        raise HTTPException(status_code=400, detail="Invalid location status filter.")

    if scope:
        query = query.filter(NewsArticle.geo_scope == scope)

    articles = query.order_by(NewsArticle.collected_at.desc()).limit(limit).all()
    return {"articles": [serialize_article(article) for article in articles], "count": len(articles)}


@router.patch("/articles/{article_id}")
def update_article_location(
    article_id: int,
    payload: LocationReviewUpdate,
    db: Session = Depends(get_database),
):
    article = db.query(NewsArticle).filter(NewsArticle.id == article_id).first()
    if not article:
        raise HTTPException(status_code=404, detail="Article not found.")

    scope = payload.geo_scope.strip().lower()
    if scope not in VALID_SCOPES:
        raise HTTPException(status_code=400, detail="Invalid geographical classification.")

    state = payload.state.strip() if payload.state else None
    city = payload.city.strip() if payload.city else None
    selected_states = list(dict.fromkeys(
        value.strip() for value in payload.detected_states if value and value.strip()
    ))

    if scope == "state" and state not in INDIAN_STATES:
        raise HTTPException(status_code=400, detail="Select a valid Indian state.")
    if scope == "city" and (state not in INDIAN_STATES or not city):
        raise HTTPException(status_code=400, detail="City classification requires a city and its state.")
    if scope == "multi_state":
        if len(selected_states) < 2 or any(value not in INDIAN_STATES for value in selected_states):
            raise HTTPException(status_code=400, detail="Multi-state classification requires at least two valid Indian states.")
        state = None
    if scope == "union_territory" and state not in UNION_TERRITORIES:
        raise HTTPException(status_code=400, detail="Select a valid Union Territory.")
    if scope in {"national", "international", "unknown"}:
        state = None
        city = None
        selected_states = []

    if scope in {"state", "city"}:
        selected_states = [state]

    article.state = state
    article.city = city
    article.geo_scope = scope
    article.detected_states = json.dumps(selected_states)
    article.location_status = "manually_verified"
    article.location_source = "manual"
    article.location_review_note = (payload.review_note or "").strip() or None
    article.location_reviewed_at = datetime.utcnow()
    db.commit()
    db.refresh(article)

    return {
        "message": "Location classification saved.",
        "article": serialize_article(article),
    }
