
from datetime import date, datetime, timedelta
import re
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload

from app.database import get_database
from app.news.models import NewsArticle, Episode, EpisodeStory, StoryScript
from app.news.trending_routes import article_trending_metrics


router = APIRouter(
    prefix="/selection",
    tags=["Automated Story Selection"]
)


# ==================================================
# EDITORIAL CONFIGURATION
# ==================================================

REQUIRED_STORIES = 5
MINIMUM_IMPORTANCE_SCORE = 60
ROLLING_WINDOW_HOURS = 24

INDIAN_STATES = {
    "andhra pradesh",
    "arunachal pradesh",
    "assam",
    "bihar",
    "chhattisgarh",
    "goa",
    "gujarat",
    "haryana",
    "himachal pradesh",
    "jharkhand",
    "karnataka",
    "kerala",
    "madhya pradesh",
    "maharashtra",
    "manipur",
    "meghalaya",
    "mizoram",
    "nagaland",
    "odisha",
    "punjab",
    "rajasthan",
    "sikkim",
    "tamil nadu",
    "telangana",
    "tripura",
    "uttar pradesh",
    "uttarakhand",
    "west bengal",
}

STATE_ALIASES = {
    "orissa": "odisha",
    "uttaranchal": "uttarakhand",
}

MEANINGFUL_UPDATE_VALUES = {
    "true",
    "yes",
    "meaningful",
    "significant",
    "updated",
    "confirmed",
}


# ==================================================
# BASIC HELPERS
# ==================================================

def normalize_state(value: Optional[str]) -> Optional[str]:
    if not value:
        return None

    state = " ".join(value.strip().casefold().split())
    state = STATE_ALIASES.get(state, state)

    if state not in INDIAN_STATES:
        return None

    return state


def article_state_for_selection(article: NewsArticle) -> Optional[str]:
    """Resolve only an explicitly supported Indian state for one state slot."""
    state = normalize_state(article.state) or normalize_state(article.ai_state)
    if state:
        return state

    text = " ".join([
        str(article.title or ""),
        str(article.summary or ""),
        str(article.url or ""),
        str(article.event_description or ""),
    ]).casefold()

    for candidate in sorted(INDIAN_STATES, key=len, reverse=True):
        if re.search(r"(?<![a-z])" + re.escape(candidate) + r"(?![a-z])", text):
            return candidate
    return None


def is_meaningful_update(article: NewsArticle) -> bool:
    value = str(article.meaningful_update or "").strip().casefold()
    return value in MEANINGFUL_UPDATE_VALUES


def latest_article_timestamp(article: NewsArticle):
    timestamps = [
        article.published_at,
        article.latest_update_at,
    ]

    timestamps = [
        timestamp for timestamp in timestamps
        if timestamp is not None
    ]

    if not timestamps:
        return None

    # Database timestamps are normally naive UTC.
    # Normalize timezone-aware values to naive UTC for comparison.
    normalized = []

    for timestamp in timestamps:
        if timestamp.tzinfo is not None:
            timestamp = timestamp.astimezone(
                __import__("datetime").timezone.utc
            ).replace(tzinfo=None)

        normalized.append(timestamp)

    return max(normalized)


def freshness_check(
    article: NewsArticle,
    now: datetime
):
    """
    Enforce a rolling 24-hour publication/update window.

    Recent events qualify when their publication or update
    timestamp is within the window.

    Older events qualify only when a meaningful update is
    explicitly recorded and its latest timestamp is within
    the rolling window.
    """

    timestamp = latest_article_timestamp(article)

    if timestamp is None:
        return False, "Publication/update timestamp missing"

    cutoff = now - timedelta(hours=ROLLING_WINDOW_HOURS)

    if timestamp < cutoff:
        return False, "Publication/update is outside the 24-hour window"

    # Event date is optional; use publication/update timestamps for freshness.
    if article.event_date is None:
        return True, "Recent publication/update; event date not established"

    if article.event_date > now.date():
        return False, "Event date is in the future"

    recent_event_cutoff = now.date() - timedelta(days=1)

    if article.event_date < recent_event_cutoff:
        if not is_meaningful_update(article):
            return False, "Older event has no confirmed meaningful update"

    return True, "Freshness requirements satisfied"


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
        "event_date": (
            article.event_date.isoformat()
            if article.event_date else None
        ),
        "event_time": (
            article.event_time.isoformat()
            if article.event_time else None
        ),
        "event_timezone": article.event_timezone,
        "event_date_evidence": article.event_date_evidence,
        "event_time_evidence": article.event_time_evidence,
        "published_at": (
            article.published_at.isoformat()
            if article.published_at else None
        ),
        "latest_update_at": (
            article.latest_update_at.isoformat()
            if article.latest_update_at else None
        ),
        "importance_score": article.importance_score,
        "scoring_reason": article.scoring_reason,
        "verification_status": article.verification_status,
        "verification_notes": article.verification_notes,
        "verification_checked_at": (
            article.verification_checked_at.isoformat()
            if article.verification_checked_at else None
        ),
        "extraction_status": article.extraction_status,
        "extraction_confidence": article.extraction_confidence,
        "event_fingerprint": article.event_fingerprint,
        "duplicate_of_id": article.duplicate_of_id,
        "meaningful_update": article.meaningful_update,
        "corroborating_source_count": (
            article.corroborating_source_count or 0
        ),
    }


# ==================================================
# AUTOMATIC ELIGIBILITY
# ==================================================

def eligibility_reasons(
    article: NewsArticle,
    now: datetime
):
    reasons = []

    if article.verification_status not in {"auto_verified", "verified"}:
        reasons.append("Automated verification not passed")

    if article.extraction_status != "completed":
        reasons.append("Event extraction incomplete")

    if article.extraction_confidence is None:
        reasons.append("Extraction confidence missing")
    elif article.extraction_confidence < 0.75:
        reasons.append("Extraction confidence below minimum")

    if article.importance_score is None:
        reasons.append("Importance score missing")
    elif article.importance_score < MINIMUM_IMPORTANCE_SCORE:
        reasons.append("Importance score below minimum")

    if article.duplicate_of_id is not None:
        reasons.append("Article is marked as a duplicate")

    if not article.event_fingerprint:
        reasons.append("Event fingerprint missing")

    fresh, freshness_reason = freshness_check(article, now)

    if not fresh:
        reasons.append(freshness_reason)

    return reasons


def candidate_payload(
    article: NewsArticle,
    now: datetime
):
    reasons = eligibility_reasons(article, now)

    data = article_payload(article)

    data["eligible_for_selection"] = len(reasons) == 0
    data["eligibility_reasons"] = reasons
    data["normalized_state"] = article_state_for_selection(article)

    return data


def validate_story_subset(articles):
    """Validate a human-curated episode.

    State and event date are categorisation/context metadata, not hard
    selection requirements. Extraction must be complete. When available,
    event fingerprints prevent selecting duplicate coverage of one event.
    """
    fingerprints = set()
    article_ids = set()

    for article in articles:
        if article.id in article_ids:
            raise HTTPException(status_code=400, detail="Duplicate article selected.")
        article_ids.add(article.id)

        if article.extraction_status != "completed":
            raise HTTPException(status_code=400, detail=f"'{article.title}' has not completed event extraction.")
        if not article.event_fingerprint:
            raise HTTPException(status_code=400, detail=f"'{article.title}' is missing its event identity. Run verification again.")

        # Verification must run so duplicate event coverage can be detected.
        fingerprint = article.event_fingerprint
        if not fingerprint:
            raise HTTPException(status_code=400, detail=f"'{article.title}' needs event verification before selection.")
        if fingerprint in fingerprints:
            raise HTTPException(status_code=400, detail="Two selected stories belong to the same event.")
        fingerprints.add(fingerprint)


def validate_story_set(articles):
    if len(articles) != REQUIRED_STORIES:
        raise HTTPException(status_code=400, detail=f"Exactly {REQUIRED_STORIES} stories are required.")
    validate_story_subset(articles)
    return True


# ==================================================
# AUTOMATIC STORY RANKING
# ==================================================

def rank_article(article: NewsArticle):
    """
    Importance score is the primary ranking criterion.
    Other available editorial scores break ties.
    """

    editorial = float(article.importance_score or 0)
    trend = float(article_trending_metrics(article)["trending_score"])
    # Editorial importance remains dominant; attention signals refine the order.
    combined = (editorial * 0.70) + (trend * 0.30)
    return (
        combined,
        editorial,
        article.public_impact_score or 0,
        article.significance_score or 0,
        article.recency_score or 0,
        article.source_reliability_score or 0,
        article.audience_interest_score or 0,
    )


def select_top_five(db: Session):
    now = datetime.utcnow()

    articles = (
        db.query(NewsArticle)
        .filter(
            NewsArticle.verification_status.in_(["auto_verified", "verified"]),
            NewsArticle.extraction_status == "completed",
            NewsArticle.duplicate_of_id.is_(None),
            NewsArticle.event_fingerprint.isnot(None),
            NewsArticle.importance_score >= MINIMUM_IMPORTANCE_SCORE,
        )
        .all()
    )

    eligible = []

    for article in articles:
        if not eligibility_reasons(article, now):
            eligible.append(article)

    eligible.sort(
        key=rank_article,
        reverse=True
    )

    selected = []
    selected_events = set()

    for article in eligible:
        fingerprint = article.event_fingerprint

        # State is descriptive metadata, not a condition for creating an episode.
        # Keep duplicate-event protection, but allow national/unknown-location
        # stories and multiple stories from the same state.
        if fingerprint and fingerprint in selected_events:
            continue

        selected.append(article)
        if fingerprint:
            selected_events.add(fingerprint)

        if len(selected) == REQUIRED_STORIES:
            break

    return selected, len(eligible)


# ==================================================
# EPISODE SERIALIZATION
# ==================================================

def episode_payload(episode: Episode):
    return {
        "id": episode.id,
        "edition_date": episode.edition_date.isoformat(),
        "title": episode.title,
        "status": episode.status,
        "created_at": (
            episode.created_at.isoformat()
            if episode.created_at else None
        ),
        "updated_at": (
            episode.updated_at.isoformat()
            if episode.updated_at else None
        ),
        "selected_count": len(episode.stories),
        "required_count": REQUIRED_STORIES,
        "shortage": max(
            0,
            REQUIRED_STORIES - len(episode.stories)
        ),
        "stories": [
            {
                "position": item.position,
                "article": article_payload(item.article),
            }
            for item in episode.stories
        ],
    }


def load_episode(db: Session, episode_id: int):
    return (
        db.query(Episode)
        .options(
            joinedload(Episode.stories).joinedload(
                EpisodeStory.article
            )
        )
        .filter(Episode.id == episode_id)
        .first()
    )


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
    now = datetime.utcnow()

    query = (
        db.query(NewsArticle)
        .filter(
            NewsArticle.extraction_status == "completed",
            NewsArticle.importance_score.isnot(None),
        )
    )

    if state:
        query = query.filter(
            NewsArticle.state.ilike(state.strip())
        )

    if category:
        query = query.filter(
            NewsArticle.category.ilike(category.strip())
        )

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
            candidate_payload(article, now)
            for article in articles
        ],
    }


# ==================================================
# STRICTLY ELIGIBLE STORIES
# ==================================================

@router.get("/eligible")
def get_eligible_stories(db: Session = Depends(get_database)):
    now = datetime.utcnow()

    articles = (
        db.query(NewsArticle)
        .filter(
            NewsArticle.verification_status.in_(["auto_verified", "verified"]),
            NewsArticle.extraction_status == "completed",
            NewsArticle.importance_score >= MINIMUM_IMPORTANCE_SCORE,
            NewsArticle.duplicate_of_id.is_(None),
            NewsArticle.event_fingerprint.isnot(None),
        )
        .order_by(NewsArticle.importance_score.desc())
        .all()
    )

    return [
        article_payload(article)
        for article in articles
        if not eligibility_reasons(article, now)
    ]


# ==================================================
# INDIVIDUAL ARTICLE DETAILS
# ==================================================

@router.get("/articles/{article_id}")
def get_article_details(
    article_id: int,
    db: Session = Depends(get_database),
):
    article = (
        db.query(NewsArticle)
        .filter(NewsArticle.id == article_id)
        .first()
    )

    if not article:
        raise HTTPException(
            status_code=404,
            detail="Article not found."
        )

    return candidate_payload(article, datetime.utcnow())


# ==================================================
# RETIRED HUMAN VERIFICATION ENDPOINT
# ==================================================

@router.post("/articles/{article_id}/verify")
def retired_human_verification(article_id: int):
    raise HTTPException(
        status_code=410,
        detail=(
            "Manual verification has been retired. "
            "Articles must pass automated event verification."
        )
    )


# ==================================================
# CREATE / UPDATE MANUAL EPISODE DRAFT
# ==================================================

from pydantic import BaseModel, Field

class StorySelectionRequest(BaseModel):
    article_ids: list[int] = Field(min_length=1, max_length=5)


@router.post("/episodes/generate")
@router.post("/episodes")
def generate_episode(db: Session = Depends(get_database)):
    """Compatibility endpoint: create a draft from the strongest eligible stories."""
    selected, eligible_count = select_top_five(db)
    if not selected:
        raise HTTPException(status_code=400, detail="No eligible stories are available yet. Check verification, extraction and scoring.")
    return create_episode_draft([item.id for item in selected], db, eligible_count)


def create_episode_draft(article_ids, db: Session, eligible_count=None):
    if len(article_ids) != len(set(article_ids)):
        raise HTTPException(status_code=400, detail="A story can only be selected once.")

    articles = db.query(NewsArticle).filter(NewsArticle.id.in_(article_ids)).all()
    if len(articles) != len(article_ids):
        raise HTTPException(status_code=404, detail="One or more selected articles were not found.")

    if len(articles) > REQUIRED_STORIES:
        raise HTTPException(status_code=400, detail="Select no more than five stories.")

    validate_story_subset(articles)

    # The production SQLite database has a UNIQUE constraint on edition_date.
    # Treat one date as one edition: update an existing empty draft rather than
    # attempting a second INSERT that would crash with IntegrityError.
    edition_date = date.today()
    episode = (
        db.query(Episode)
        .filter(Episode.edition_date == edition_date)
        .first()
    )

    if episode:
        if episode.status == "ready":
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Today's edition is already selected: Episode #{episode.id} — "
                    f"'{episode.title}' ({edition_date.isoformat()}, status: {episode.status}). "
                    "Open this existing approved edition in Episodes or Script Studio; "
                    "it cannot be replaced by creating another episode for the same date."
                ),
            )

        existing_scripts = (
            db.query(StoryScript.id)
            .filter(StoryScript.episode_id == episode.id)
            .first()
        )
        if existing_scripts:
            raise HTTPException(
                status_code=409,
                detail=(
                    "A draft already exists for today and has generated scripts. "
                    "Open that draft and update its stories there so existing scripts "
                    "are not silently discarded."
                ),
            )

        episode.stories.clear()
        db.flush()
        episode.title = "Publicnewsbrief.com"
        episode.status = "draft"
        episode.approved_at = None
        message = f"Updated today's existing draft with {len(articles)} selected stories."
    else:
        episode = Episode(
            edition_date=edition_date,
            title="Publicnewsbrief.com",
            status="draft",
        )
        db.add(episode)
        db.flush()
        message = f"Saved {len(articles)} selected stories as an episode draft."

    for position, article in enumerate(articles, start=1):
        episode.stories.append(
            EpisodeStory(article_id=article.id, position=position)
        )

    try:
        db.commit()
    except Exception:
        db.rollback()
        # A concurrent request may have created today's edition after our
        # initial lookup. Convert that race into a useful conflict, not a 500.
        concurrent_episode = (
            db.query(Episode)
            .filter(Episode.edition_date == edition_date)
            .first()
        )
        if concurrent_episode:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Today's edition was created by another request. "
                    "Refresh the Episodes page and open the existing draft."
                ),
            )
        raise

    updated = load_episode(db, episode.id)
    return {
        "status": "draft",
        "message": message,
        "eligible_story_count": eligible_count,
        "episode": episode_payload(updated),
    }


@router.post("/episodes/draft")
def save_episode_draft(request: StorySelectionRequest, db: Session = Depends(get_database)):
    return create_episode_draft(request.article_ids, db)


# ==================================================
# GET ALL EPISODES
# ==================================================

@router.get("/episodes")
def get_episodes(db: Session = Depends(get_database)):
    episodes = (
        db.query(Episode)
        .options(
            joinedload(Episode.stories).joinedload(
                EpisodeStory.article
            )
        )
        .order_by(Episode.edition_date.desc())
        .all()
    )

    return [
        episode_payload(episode)
        for episode in episodes
    ]


# ==================================================
# GET ONE EPISODE
# ==================================================

@router.delete("/episodes/{episode_id}")
def delete_episode(episode_id: int, db: Session = Depends(get_database)):
    episode = db.query(Episode).filter(Episode.id == episode_id).first()
    if not episode:
        raise HTTPException(status_code=404, detail="Episode not found.")

    # Remove generated scripts first; episode stories are deleted by the
    # Episode relationship's delete-orphan cascade.
    deleted_scripts = (
        db.query(StoryScript)
        .filter(StoryScript.episode_id == episode_id)
        .delete(synchronize_session=False)
    )
    db.delete(episode)
    db.commit()
    return {
        "deleted": True,
        "episode_id": episode_id,
        "deleted_scripts": deleted_scripts,
        "message": f"Episode #{episode_id} and its scripts were permanently deleted.",
    }


@router.get("/episodes/{episode_id}")
def get_episode(
    episode_id: int,
    db: Session = Depends(get_database),
):
    episode = load_episode(db, episode_id)

    if not episode:
        raise HTTPException(
            status_code=404,
            detail="Episode not found."
        )

    return episode_payload(episode)


# ==================================================
# MANUAL STORY SELECTION AND APPROVAL
# ==================================================

@router.put("/episodes/{episode_id}/stories")
def update_episode_stories(episode_id: int, request: StorySelectionRequest, db: Session = Depends(get_database)):
    episode = load_episode(db, episode_id)
    if not episode:
        raise HTTPException(status_code=404, detail="Episode not found.")
    if episode.status == "ready":
        raise HTTPException(status_code=409, detail="Approved episodes cannot be changed.")
    articles = db.query(NewsArticle).filter(NewsArticle.id.in_(request.article_ids)).all()
    if len(articles) != len(request.article_ids):
        raise HTTPException(status_code=404, detail="One or more selected stories were not found.")
    validate_story_subset(articles)
    episode.stories.clear()
    db.flush()
    for position, article in enumerate(articles, start=1):
        episode.stories.append(EpisodeStory(article_id=article.id, position=position))
    episode.status = "draft"
    episode.approved_at = None
    db.commit()
    return {"message":"Episode draft updated.", "episode":episode_payload(load_episode(db, episode_id))}


@router.post("/episodes/{episode_id}/approve")
def approve_episode(episode_id: int, db: Session = Depends(get_database)):
    episode = load_episode(db, episode_id)
    if not episode:
        raise HTTPException(status_code=404, detail="Episode not found.")
    articles = [item.article for item in episode.stories]
    validate_story_set(articles)
    episode.status = "ready"
    episode.approved_at = datetime.utcnow()
    db.commit()
    return {"message":"Episode approved. You can now generate its scripts.", "episode":episode_payload(load_episode(db, episode_id))}
