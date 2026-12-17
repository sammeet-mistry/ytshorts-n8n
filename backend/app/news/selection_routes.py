
from datetime import date, datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from app.database import get_database
from app.news.models import NewsArticle, Episode, EpisodeStory


router = APIRouter(prefix="/selection", tags=["Editorial Selection"])


class StorySelectionRequest(BaseModel):
    article_ids: List[int] = Field(default_factory=list)


def article_payload(article: NewsArticle):
    return {
        "id": article.id,
        "title": article.title,
        "url": article.url,
        "source": article.source,
        "summary": article.summary,
        "state": article.state,
        "city": article.city,
        "district": article.district,
        "category": article.category,
        "event_date": article.event_date,
        "event_time": article.event_time,
        "event_timezone": article.event_timezone,
        "event_date_evidence": article.event_date_evidence,
        "event_time_evidence": article.event_time_evidence,
        "importance_score": article.importance_score,
        "scoring_reason": article.scoring_reason,
        "verification_status": article.verification_status,
        "verification_notes": article.verification_notes,
        "extraction_status": article.extraction_status,
        "extraction_confidence": article.extraction_confidence,
        "event_fingerprint": article.event_fingerprint,
        "duplicate_of_id": article.duplicate_of_id,
    }


def episode_payload(episode: Episode):
    return {
        "id": episode.id,
        "edition_date": episode.edition_date,
        "title": episode.title,
        "status": episode.status,
        "created_at": episode.created_at,
        "approved_at": episode.approved_at,
        "stories": [
            {
                "position": item.position,
                "article": article_payload(item.article),
            }
            for item in episode.stories
        ],
    }


def candidate_payload(article: NewsArticle):
    reasons = []

    if article.extraction_status != "completed":
        reasons.append("Extraction incomplete")

    if article.importance_score is None:
        reasons.append("Importance score missing")

    if not article.state:
        reasons.append("State not identified")

    if article.verification_status != "verified":
        reasons.append("Human verification pending")

    if article.duplicate_of_id is not None:
        reasons.append("Marked as duplicate")

    data = article_payload(article)
    data["eligible_for_selection"] = len(reasons) == 0
    data["eligibility_reasons"] = reasons

    return data


def validate_story_set(articles):
    if len(articles) > 5:
        raise HTTPException(
            status_code=400,
            detail="An episode can contain a maximum of five stories.",
        )

    states = []
    fingerprints = []
    article_ids = set()

    for article in articles:
        if article.id in article_ids:
            raise HTTPException(
                status_code=400,
                detail="The same article cannot be selected twice.",
            )

        article_ids.add(article.id)

        if article.verification_status != "verified":
            raise HTTPException(
                status_code=400,
                detail=f"Story {article.id} has not been human-verified.",
            )

        if article.extraction_status != "completed":
            raise HTTPException(
                status_code=400,
                detail=f"Story {article.id} has incomplete event extraction.",
            )

        if not article.state:
            raise HTTPException(
                status_code=400,
                detail=f"Story {article.id} has no identified state.",
            )

        state = article.state.strip().casefold()

        if state in states:
            raise HTTPException(
                status_code=400,
                detail=f"Duplicate state selected: {article.state}.",
            )

        states.append(state)

        if article.duplicate_of_id is not None:
            raise HTTPException(
                status_code=400,
                detail=f"Story {article.id} is marked as a duplicate event.",
            )

        fingerprint = article.event_fingerprint

        if not fingerprint:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Story {article.id} has no event fingerprint. "
                    "Its event identity must be established before approval."
                ),
            )

        if fingerprint in fingerprints:
            raise HTTPException(
                status_code=400,
                detail="Two selected stories belong to the same event.",
            )

        fingerprints.append(fingerprint)

    return True


# ==================================================
# EDITORIAL CANDIDATES
# ==================================================

@router.get("/candidates")
def get_candidates(
    state: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    verification_status: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=300),
    db: Session = Depends(get_database),
):
    query = (
        db.query(NewsArticle)
        .filter(
            NewsArticle.extraction_status == "completed",
            NewsArticle.importance_score.isnot(None),
        )
    )

    if state:
        query = query.filter(NewsArticle.state.ilike(state.strip()))

    if category:
        query = query.filter(NewsArticle.category.ilike(category.strip()))

    if verification_status:
        query = query.filter(
            NewsArticle.verification_status == verification_status.strip()
        )

    articles = (
        query
        .order_by(NewsArticle.importance_score.desc())
        .limit(limit)
        .all()
    )

    return {
        "total": len(articles),
        "filters": {
            "state": state,
            "category": category,
            "verification_status": verification_status,
        },
        "candidates": [
            candidate_payload(article)
            for article in articles
        ],
    }


# ==================================================
# STRICTLY ELIGIBLE STORIES
# ==================================================

@router.get("/eligible")
def get_eligible_stories(db: Session = Depends(get_database)):
    articles = (
        db.query(NewsArticle)
        .filter(
            NewsArticle.verification_status == "verified",
            NewsArticle.extraction_status == "completed",
            NewsArticle.state.isnot(None),
            NewsArticle.importance_score.isnot(None),
            NewsArticle.duplicate_of_id.is_(None),
            NewsArticle.event_fingerprint.isnot(None),
        )
        .order_by(NewsArticle.importance_score.desc())
        .all()
    )

    return [article_payload(article) for article in articles]


# ==================================================
# INDIVIDUAL ARTICLE DETAILS
# ==================================================

@router.get("/articles/{article_id}")
def get_article_details(
    article_id: int,
    db: Session = Depends(get_database),
):
    article = db.query(NewsArticle).filter(
        NewsArticle.id == article_id
    ).first()

    if not article:
        raise HTTPException(status_code=404, detail="Article not found.")

    return candidate_payload(article)


# ==================================================
# HUMAN VERIFICATION
# ==================================================

@router.post("/articles/{article_id}/verify")
def human_verify_article(
    article_id: int,
    db: Session = Depends(get_database),
):
    article = db.query(NewsArticle).filter(
        NewsArticle.id == article_id
    ).first()

    if not article:
        raise HTTPException(status_code=404, detail="Article not found.")

    if article.extraction_status != "completed":
        raise HTTPException(
            status_code=400,
            detail="Complete event extraction before verifying this story.",
        )

    if not article.state:
        raise HTTPException(
            status_code=400,
            detail="A state must be identified before verification.",
        )

    article.verification_status = "verified"
    article.verification_checked_at = datetime.utcnow()

    existing_notes = (article.verification_notes or "").strip()

    article.verification_notes = (
        existing_notes
        + "\nHuman editorial verification recorded."
    ).strip()

    db.commit()
    db.refresh(article)

    return {
        "status": "success",
        "message": "Story marked as human-verified.",
        "article": article_payload(article),
    }


# ==================================================
# CREATE EPISODE
# ==================================================

@router.post("/episodes")
def create_episode(db: Session = Depends(get_database)):
    today = date.today()

    existing = db.query(Episode).filter(
        Episode.edition_date == today
    ).first()

    if existing:
        return {
            "message": "An episode already exists for this edition date.",
            "episode": episode_payload(existing),
        }

    episode = Episode(
        edition_date=today,
        title="India in 5 Stories",
        status="draft",
    )

    db.add(episode)
    db.commit()
    db.refresh(episode)

    return {
        "message": "Draft episode created.",
        "episode": episode_payload(episode),
    }


# ==================================================
# GET ALL EPISODES
# ==================================================

@router.get("/episodes")
def get_episodes(db: Session = Depends(get_database)):
    episodes = (
        db.query(Episode)
        .options(
            joinedload(Episode.stories).joinedload(EpisodeStory.article)
        )
        .order_by(Episode.edition_date.desc())
        .all()
    )

    return [episode_payload(episode) for episode in episodes]


# ==================================================
# GET ONE EPISODE
# ==================================================

@router.get("/episodes/{episode_id}")
def get_episode(
    episode_id: int,
    db: Session = Depends(get_database),
):
    episode = (
        db.query(Episode)
        .options(
            joinedload(Episode.stories).joinedload(EpisodeStory.article)
        )
        .filter(Episode.id == episode_id)
        .first()
    )

    if not episode:
        raise HTTPException(status_code=404, detail="Episode not found.")

    return episode_payload(episode)


# ==================================================
# SAVE EPISODE STORIES
# ==================================================

@router.put("/episodes/{episode_id}/stories")
def save_episode_stories(
    episode_id: int,
    request: StorySelectionRequest,
    db: Session = Depends(get_database),
):
    episode = db.query(Episode).filter(
        Episode.id == episode_id
    ).first()

    if not episode:
        raise HTTPException(status_code=404, detail="Episode not found.")

    if episode.status == "approved":
        raise HTTPException(
            status_code=409,
            detail="An approved episode cannot be edited.",
        )

    if len(request.article_ids) != len(set(request.article_ids)):
        raise HTTPException(
            status_code=400,
            detail="Duplicate article IDs were submitted.",
        )

    articles = (
        db.query(NewsArticle)
        .filter(NewsArticle.id.in_(request.article_ids))
        .all()
        if request.article_ids else []
    )

    if len(articles) != len(request.article_ids):
        raise HTTPException(
            status_code=404,
            detail="One or more selected articles do not exist.",
        )

    validate_story_set(articles)

    try:
        episode.stories.clear()
        db.flush()

        for position, article_id in enumerate(request.article_ids, start=1):
            db.add(
                EpisodeStory(
                    episode_id=episode.id,
                    article_id=article_id,
                    position=position,
                )
            )

        episode.status = "draft"
        episode.approved_at = None

        db.commit()

    except Exception:
        db.rollback()
        raise

    updated = (
        db.query(Episode)
        .options(
            joinedload(Episode.stories).joinedload(EpisodeStory.article)
        )
        .filter(Episode.id == episode_id)
        .first()
    )

    return {
        "message": "Episode selection saved.",
        "episode": episode_payload(updated),
        "selected_count": len(request.article_ids),
        "required_count": 5,
    }


# ==================================================
# APPROVE EPISODE
# ==================================================

@router.post("/episodes/{episode_id}/approve")
def approve_episode(
    episode_id: int,
    db: Session = Depends(get_database),
):
    episode = (
        db.query(Episode)
        .options(
            joinedload(Episode.stories).joinedload(EpisodeStory.article)
        )
        .filter(Episode.id == episode_id)
        .first()
    )

    if not episode:
        raise HTTPException(status_code=404, detail="Episode not found.")

    if episode.status == "approved":
        raise HTTPException(
            status_code=409,
            detail="This episode has already been approved.",
        )

    articles = [item.article for item in episode.stories]

    if len(articles) != 5:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Exactly five stories are required. "
                f"Current count: {len(articles)}."
            ),
        )

    validate_story_set(articles)

    episode.status = "approved"
    episode.approved_at = datetime.utcnow()

    db.commit()
    db.refresh(episode)

    return {
        "status": "approved",
        "message": "The five-story episode has been approved for production.",
        "episode": episode_payload(episode),
    }
