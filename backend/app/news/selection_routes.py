from datetime import date, datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload

from app.database import get_database
from app.news.models import NewsArticle, Episode, EpisodeStory


router = APIRouter(
    prefix="/selection",
    tags=["Automated Story Selection"],
)


# ==================================================
# AUTOMATED SELECTION CONFIGURATION
# ==================================================

REQUIRED_STORIES = 5
MINIMUM_IMPORTANCE_SCORE = 60
MINIMUM_SOURCE_RELIABILITY = 12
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
# DATE / STATE HELPERS
# ==================================================

def utc_now_naive() -> datetime:
    """Return UTC now as a naive datetime for database comparisons."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def normalize_datetime(value: Optional[datetime]) -> Optional[datetime]:
    if value is None:
        return None

    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    return value


def normalize_state(value: Optional[str]) -> Optional[str]:
    if not value:
        return None

    state = " ".join(value.strip().casefold().split())
    state = STATE_ALIASES.get(state, state)

    return state if state in INDIAN_STATES else None


def is_meaningful_update(article: NewsArticle) -> bool:
    value = str(article.meaningful_update or "").strip().casefold()
    return value in MEANINGFUL_UPDATE_VALUES


def latest_article_timestamp(article: NewsArticle) -> Optional[datetime]:
    timestamps = [
        normalize_datetime(article.published_at),
        normalize_datetime(article.latest_update_at),
    ]
    timestamps = [value for value in timestamps if value is not None]

    return max(timestamps) if timestamps else None


def event_identity(article: NewsArticle) -> str:
    """
    Use the deduplication fingerprint when available.
    Fall back to the article ID so a missing fingerprint does
    not disqualify an otherwise strong story.
    """
    if article.event_fingerprint:
        return str(article.event_fingerprint)

    return f"article:{article.id}"


# ==================================================
# FRESHNESS AND ELIGIBILITY
# ==================================================

def freshness_check(
    article: NewsArticle,
    now: datetime,
):
    """
    Articles must have a publication or update timestamp inside
    the rolling 24-hour window.

    Event dates are optional. If an extracted event date shows
    that the underlying event is older than 24 hours, an explicit
    meaningful update is required. A missing event date alone
    does not make a recent article ineligible.
    """
    timestamp = latest_article_timestamp(article)

    if timestamp is None:
        return False, "Publication/update timestamp missing"

    cutoff = now - timedelta(hours=ROLLING_WINDOW_HOURS)

    if timestamp > now + timedelta(minutes=5):
        return False, "Publication/update timestamp is in the future"

    if timestamp < cutoff:
        return False, "Publication/update is outside the 24-hour window"

    if article.event_date is not None:
        if article.event_date > now.date():
            return False, "Event date is in the future"

        if article.event_date < now.date() - timedelta(days=1):
            if not is_meaningful_update(article):
                return (
                    False,
                    "Older event has no confirmed meaningful update",
                )

    return True, "Publication/update is within the rolling 24-hour window"


def eligibility_reasons(
    article: NewsArticle,
    now: datetime,
):
    reasons = []

    if article.verification_status != "verified":
        reasons.append("Automated credibility checks have not passed")

    if article.extraction_status != "completed":
        reasons.append("Event extraction incomplete")

    if not article.title or not article.title.strip():
        reasons.append("Article title missing")

    if not article.url:
        reasons.append("Article URL missing")

    if article.importance_score is None:
        reasons.append("Importance score missing")
    elif article.importance_score < MINIMUM_IMPORTANCE_SCORE:
        reasons.append(
            f"Importance score below {MINIMUM_IMPORTANCE_SCORE}"
        )

    reliability = article.source_reliability_score

    if reliability is None:
        reasons.append("Source reliability score missing")
    elif reliability < MINIMUM_SOURCE_RELIABILITY:
        reasons.append(
            f"Source reliability below {MINIMUM_SOURCE_RELIABILITY}/20"
        )

    if not normalize_state(article.state):
        reasons.append("Valid Indian state not identified")

    if article.duplicate_of_id is not None:
        reasons.append("Article is a duplicate of another event report")

    fresh, freshness_reason = freshness_check(article, now)

    if not fresh:
        reasons.append(freshness_reason)

    return reasons


# ==================================================
# SERIALIZATION
# ==================================================

def article_payload(article: NewsArticle):
    return {
        "id": article.id,
        "title": article.title,
        "url": article.url,
        "source": article.source,
        "summary": article.summary,
        "state": article.state,
        "normalized_state": normalize_state(article.state),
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
        "public_impact_score": article.public_impact_score,
        "significance_score": article.significance_score,
        "recency_score": article.recency_score,
        "source_reliability_score": article.source_reliability_score,
        "audience_interest_score": article.audience_interest_score,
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


def candidate_payload(article: NewsArticle, now: datetime):
    reasons = eligibility_reasons(article, now)
    data = article_payload(article)

    data["eligible_for_selection"] = not reasons
    data["eligibility_reasons"] = reasons

    return data


# ==================================================
# STORY-SET VALIDATION
# ==================================================

def validate_story_set(articles):
    if len(articles) != REQUIRED_STORIES:
        raise HTTPException(
            status_code=400,
            detail=f"Exactly {REQUIRED_STORIES} stories are required.",
        )

    article_ids = set()
    event_ids = set()
    now = utc_now_naive()

    for article in articles:
        if article.id in article_ids:
            raise HTTPException(
                status_code=400,
                detail="Duplicate article selected.",
            )

        article_ids.add(article.id)

        reasons = eligibility_reasons(article, now)

        if reasons:
            raise HTTPException(
                status_code=400,
                detail={
                    "article_id": article.id,
                    "title": article.title,
                    "reasons": reasons,
                },
            )

        identity = event_identity(article)

        if identity in event_ids:
            raise HTTPException(
                status_code=400,
                detail="Two selected stories belong to the same event.",
            )

        event_ids.add(identity)

    # Repeated states are allowed. The selector prefers state
    # diversity but never sacrifices a stronger story just to
    # force five different states.


# ==================================================
# AUTOMATIC STORY RANKING
# ==================================================

def rank_article(article: NewsArticle):
    """
    Importance is the primary ranking criterion.
    The component scores break ties in a consistent order.
    """
    return (
        article.importance_score or 0,
        article.public_impact_score or 0,
        article.significance_score or 0,
        article.recency_score or 0,
        article.source_reliability_score or 0,
        article.audience_interest_score or 0,
    )


def select_top_five(db: Session):
    now = utc_now_naive()

    articles = (
        db.query(NewsArticle)
        .filter(
            NewsArticle.verification_status == "verified",
            NewsArticle.extraction_status == "completed",
            NewsArticle.duplicate_of_id.is_(None),
            NewsArticle.importance_score >= MINIMUM_IMPORTANCE_SCORE,
        )
        .all()
    )

    eligible = [
        article
        for article in articles
        if not eligibility_reasons(article, now)
    ]

    eligible.sort(key=rank_article, reverse=True)

    # Start with the five highest-priority unique events.
    # Importance remains the deciding factor; geography is a
    # preference and must not displace a materially stronger story.
    selected = []
    selected_events = set()

    for article in eligible:
        identity = event_identity(article)

        if identity in selected_events:
            continue

        selected.append(article)
        selected_events.add(identity)

        if len(selected) == REQUIRED_STORIES:
            break

    # Prefer state diversity only when an alternative is close
    # to the current fifth story's importance score. This avoids
    # selecting a weak regional story merely to fill a state.
    DIVERSITY_SCORE_TOLERANCE = 10

    if len(selected) == REQUIRED_STORIES:
        selected.sort(key=rank_article, reverse=True)

        for candidate in eligible:
            if len(selected) < REQUIRED_STORIES:
                break

            candidate_state = normalize_state(candidate.state)
            if not candidate_state:
                continue

            selected_states = {
                normalize_state(item.state)
                for item in selected
            }

            if candidate_state in selected_states:
                continue

            if event_identity(candidate) in selected_events:
                continue

            weakest = selected[-1]
            weakest_score = weakest.importance_score or 0
            candidate_score = candidate.importance_score or 0

            if candidate_score < weakest_score - DIVERSITY_SCORE_TOLERANCE:
                # Eligible alternative is too weak to justify
                # replacing a higher-priority selected story.
                break

            selected_events.discard(event_identity(weakest))
            selected.remove(weakest)
            selected.append(candidate)
            selected_events.add(event_identity(candidate))
            selected.sort(key=rank_article, reverse=True)

    return selected, len(eligible)


# ==================================================
# EPISODE SERIALIZATION
# ==================================================

def episode_payload(episode: Episode):
    stories = sorted(
        episode.stories,
        key=lambda item: item.position,
    )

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
        "selected_count": len(stories),
        "required_count": REQUIRED_STORIES,
        "shortage": max(0, REQUIRED_STORIES - len(stories)),
        "stories": [
            {
                "position": item.position,
                "article": article_payload(item.article),
            }
            for item in stories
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
# CANDIDATE ENDPOINTS
# ==================================================

@router.get("/candidates")
def get_candidates(
    state: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    verification_status: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=300),
    db: Session = Depends(get_database),
):
    now = utc_now_naive()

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


@router.get("/eligible")
def get_eligible_stories(db: Session = Depends(get_database)):
    now = utc_now_naive()

    articles = (
        db.query(NewsArticle)
        .filter(
            NewsArticle.verification_status == "verified",
            NewsArticle.extraction_status == "completed",
            NewsArticle.importance_score >= MINIMUM_IMPORTANCE_SCORE,
            NewsArticle.duplicate_of_id.is_(None),
        )
        .all()
    )

    eligible = [
        article
        for article in articles
        if not eligibility_reasons(article, now)
    ]

    eligible.sort(key=rank_article, reverse=True)

    return [article_payload(article) for article in eligible]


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
            detail="Article not found.",
        )

    return candidate_payload(article, utc_now_naive())


# ==================================================
# RETIRED MANUAL VERIFICATION ENDPOINT
# ==================================================

@router.post("/articles/{article_id}/verify")
def retired_human_verification(article_id: int):
    raise HTTPException(
        status_code=410,
        detail=(
            "Manual verification has been retired. "
            "Articles pass through automated credibility checks."
        ),
    )


# ==================================================
# AUTOMATIC EPISODE GENERATION
# ==================================================

@router.post("/episodes/generate")
@router.post("/episodes")
def generate_episode(db: Session = Depends(get_database)):
    today = date.today()
    selected, eligible_count = select_top_five(db)

    existing = (
        db.query(Episode)
        .filter(Episode.edition_date == today)
        .first()
    )

    try:
        if existing:
            episode = existing
            episode.stories.clear()
            db.flush()
        else:
            episode = Episode(
                edition_date=today,
                title="India in 5 Stories",
                status="insufficient_stories",
            )
            db.add(episode)
            db.flush()

        for position, article in enumerate(selected, start=1):
            episode.stories.append(
                EpisodeStory(
                    article_id=article.id,
                    position=position,
                )
            )

        if len(selected) == REQUIRED_STORIES:
            validate_story_set(selected)
            episode.status = "ready"
            message = "Five high-priority stories selected automatically."
        else:
            episode.status = "insufficient_stories"
            message = (
                f"Only {len(selected)} of {REQUIRED_STORIES} "
                "eligible stories qualified. No weak stories were added."
            )

        # The episode is generated automatically; no manual approval.
        episode.approved_at = None

        db.commit()

        updated = load_episode(db, episode.id)

        selected_states = {
            normalize_state(article.state)
            for article in selected
            if normalize_state(article.state)
        }

        return {
            "status": updated.status,
            "message": message,
            "eligible_story_count": eligible_count,
            "selected_story_count": len(selected),
            "required_story_count": REQUIRED_STORIES,
            "shortage": max(0, REQUIRED_STORIES - len(selected)),
            "distinct_state_count": len(selected_states),
            "episode": episode_payload(updated),
        }

    except Exception:
        db.rollback()
        raise


# ==================================================
# EPISODE HISTORY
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

    return [episode_payload(episode) for episode in episodes]


@router.get("/episodes/{episode_id}")
def get_episode(
    episode_id: int,
    db: Session = Depends(get_database),
):
    episode = load_episode(db, episode_id)

    if not episode:
        raise HTTPException(
            status_code=404,
            detail="Episode not found.",
        )

    return episode_payload(episode)


# ==================================================
# RETIRED MANUAL STORY SELECTION / APPROVAL
# ==================================================

@router.put("/episodes/{episode_id}/stories")
def retired_manual_story_selection(episode_id: int):
    raise HTTPException(
        status_code=410,
        detail=(
            "Manual story selection has been retired. "
            "Use POST /selection/episodes/generate."
        ),
    )


@router.post("/episodes/{episode_id}/approve")
def retired_episode_approval(episode_id: int):
    raise HTTPException(
        status_code=410,
        detail=(
            "Manual episode approval has been retired. "
            "Episodes become ready automatically when five "
            "eligible stories pass the automated selection checks."
        ),
    )
