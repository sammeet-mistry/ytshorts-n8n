
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload

from app.database import get_database
from app.news.models import NewsArticle, Episode, EpisodeStory


router = APIRouter(
    prefix="/selection",
    tags=["Automated Story Selection"]
)


# ==================================================
# EDITORIAL CONFIGURATION
# ==================================================

REQUIRED_STORIES = 5

MINIMUM_IMPORTANCE_SCORE = 60
MINIMUM_SOURCE_RELIABILITY = 12

EXCEPTIONAL_NATIONAL_SCORE = 85

ROLLING_WINDOW_HOURS = 24
MINIMUM_EXTRACTION_CONFIDENCE = 0.75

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

NATIONAL_LOCATION_VALUES = {
    "india",
    "national",
    "nationwide",
    "pan india",
    "all india",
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

def normalize_datetime(value):
    """
    Convert datetime values to UTC-naive datetimes.

    This prevents comparisons between timezone-aware and
    timezone-naive datetime objects.
    """

    if value is None:
        return None

    if not isinstance(value, datetime):
        return None

    if value.tzinfo is not None:
        return value.astimezone(
            timezone.utc
        ).replace(tzinfo=None)

    return value


def normalize_state(value: Optional[str]) -> Optional[str]:

    if not value:
        return None

    state = " ".join(
        value.strip().casefold().split()
    )

    state = STATE_ALIASES.get(state, state)

    if state not in INDIAN_STATES:
        return None

    return state


def raw_location(article: NewsArticle) -> str:

    return " ".join(
        str(article.state or "").strip().casefold().split()
    )


def is_national_story(article: NewsArticle) -> bool:
    """
    Recognise explicitly identified India-wide stories.

    A missing or invalid state alone does not make an
    article a national story.
    """

    location = raw_location(article)

    if location in NATIONAL_LOCATION_VALUES:
        return True

    category = str(
        article.category or ""
    ).strip().casefold()

    national_categories = {
        "national",
        "national news",
        "india",
        "india news",
    }

    return category in national_categories


def is_meaningful_update(article: NewsArticle) -> bool:

    value = str(
        article.meaningful_update or ""
    ).strip().casefold()

    return value in MEANINGFUL_UPDATE_VALUES


def is_exceptional_national_story(
    article: NewsArticle,
) -> bool:

    score = article.importance_score or 0

    return (
        is_national_story(article)
        and score >= EXCEPTIONAL_NATIONAL_SCORE
    )


# ==================================================
# PUBLICATION TIMESTAMP
# ==================================================

def latest_article_timestamp(article: NewsArticle):
    """
    Use the publication timestamp by default.

    Use latest_update_at only when a meaningful update
    has been explicitly confirmed.
    """

    published_at = normalize_datetime(
        article.published_at
    )

    latest_update_at = normalize_datetime(
        article.latest_update_at
    )

    if (
        latest_update_at is not None
        and is_meaningful_update(article)
    ):

        if published_at is None:
            return latest_update_at

        return max(
            published_at,
            latest_update_at,
        )

    return published_at


# ==================================================
# FRESHNESS VALIDATION
# ==================================================

def freshness_check(
    article: NewsArticle,
    now: datetime,
):
    """
    Enforce the rolling 24-hour article publication window.

    Routine republication does not reset article freshness.
    """

    normalized_now = normalize_datetime(now)

    if normalized_now is None:
        return False, "Current timestamp is invalid"

    timestamp = latest_article_timestamp(article)

    if timestamp is None:
        return False, "Publication timestamp missing"

    cutoff = now - timedelta(
        hours=ROLLING_WINDOW_HOURS
    )

    if timestamp > now:
        return False, "Publication timestamp is in the future"

    if timestamp < cutoff:
        return False, "Publication is outside the 24-hour window"

    if article.event_date is None:
        return False, "Event date missing"

    if article.event_date > now.date():
        return False, "Event date is in the future"

    recent_event_cutoff = now.date() - timedelta(days=1)

    if (
        article.event_date < recent_event_cutoff
        and not is_meaningful_update(article)
    ):
        return (
            False,
            "Older event has no confirmed meaningful update",
        )

    return True, "Freshness requirements satisfied"


# ==================================================
# ARTICLE SERIALIZATION
# ==================================================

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


# ==================================================
# AUTOMATIC ELIGIBILITY
# ==================================================

def eligibility_reasons(
    article: NewsArticle,
    now: datetime,
):
    reasons = []

    if article.verification_status != "auto_verified":
        reasons.append(
            "Automated verification not passed"
        )

    if article.extraction_status != "completed":
        reasons.append(
            "Event extraction incomplete"
        )

    if article.event_date is None:
        reasons.append(
            "Event date missing"
        )

    if not article.event_date_evidence:
        reasons.append(
            "Event date evidence missing"
        )

    if article.extraction_confidence is None:
        reasons.append(
            "Extraction confidence missing"
        )

    elif article.extraction_confidence < MINIMUM_EXTRACTION_CONFIDENCE:
        reasons.append(
            "Extraction confidence below minimum"
        )

    if article.importance_score is None:
        reasons.append(
            "Importance score missing"
        )

    elif article.importance_score < MINIMUM_IMPORTANCE_SCORE:
        reasons.append(
            "Importance score below minimum"
        )

    # Source reliability is a separate qualification gate.
    if article.source_reliability_score is None:
        reasons.append(
            "Source reliability score missing"
        )

    elif article.source_reliability_score < MINIMUM_SOURCE_RELIABILITY:
        reasons.append(
            "Source reliability below minimum"
        )

    # A valid Indian state OR an explicitly national location
    # is required.
    if (
        not normalize_state(article.state)
        and not is_national_story(article)
    ):
        reasons.append(
            "Valid Indian state or national location not identified"
        )

    if article.duplicate_of_id is not None:
        reasons.append(
            "Article is marked as a duplicate"
        )

    if not article.event_fingerprint:
        reasons.append(
            "Event fingerprint missing"
        )

    fresh, freshness_reason = freshness_check(
        article,
        now,
    )

    if not fresh:
        reasons.append(freshness_reason)

    return reasons


def candidate_payload(
    article: NewsArticle,
    now: datetime,
):

    reasons = eligibility_reasons(
        article,
        now,
    )

    data = article_payload(article)

    data["eligible_for_selection"] = len(reasons) == 0
    data["eligibility_reasons"] = reasons
    data["normalized_state"] = normalize_state(article.state)
    data["is_national"] = is_national_story(article)
    data["is_exceptional_national"] = (
        is_exceptional_national_story(article)
    )

    return data


# ==================================================
# STORY SET VALIDATION
# ==================================================

def validate_story_set(articles):

    if len(articles) != REQUIRED_STORIES:
        raise HTTPException(
            status_code=400,
            detail=f"Exactly {REQUIRED_STORIES} stories are required.",
        )

    fingerprints = set()
    article_ids = set()

    now = datetime.utcnow()

    for article in articles:

        if article.id in article_ids:
            raise HTTPException(
                status_code=400,
                detail="Duplicate article selected.",
            )

        article_ids.add(article.id)

        reasons = eligibility_reasons(
            article,
            now,
        )

        if reasons:
            raise HTTPException(
                status_code=400,
                detail={
                    "article_id": article.id,
                    "title": article.title,
                    "reasons": reasons,
                },
            )

        fingerprint = article.event_fingerprint

        if fingerprint in fingerprints:
            raise HTTPException(
                status_code=400,
                detail="Two selected stories belong to the same event.",
            )

        fingerprints.add(fingerprint)

    return True


# ==================================================
# AUTOMATIC STORY RANKING
# ==================================================

def rank_article(article: NewsArticle):

    return (
        article.importance_score or 0,
        article.public_impact_score or 0,
        article.significance_score or 0,
        article.recency_score or 0,
        article.audience_interest_score or 0,
        article.source_reliability_score or 0,
    )


# ==================================================
# DIVERSITY-AWARE TOP FIVE SELECTION
# ==================================================

def select_top_five(db: Session):
    """
    Select up to five qualifying stories.

    Selection strategy:

    1. Apply all eligibility gates.
    2. Remove duplicate events.
    3. Prioritise exceptional national stories.
    4. Prefer one story per Indian state.
    5. Fill remaining positions with the strongest
       eligible stories, even if a state repeats.

    No weak or unqualified article is added merely to
    fill all five positions.
    """

    now = datetime.utcnow()

    articles = (
        db.query(NewsArticle)
        .filter(
            NewsArticle.verification_status == "auto_verified",
            NewsArticle.extraction_status == "completed",
            NewsArticle.duplicate_of_id.is_(None),
            NewsArticle.event_fingerprint.isnot(None),
            NewsArticle.event_date.isnot(None),
            NewsArticle.importance_score >= MINIMUM_IMPORTANCE_SCORE,
            NewsArticle.source_reliability_score.isnot(None),
            NewsArticle.source_reliability_score >= MINIMUM_SOURCE_RELIABILITY,
        )
        .all()
    )

    eligible = []

    for article in articles:

        if not eligibility_reasons(article, now):
            eligible.append(article)

    eligible.sort(
        key=rank_article,
        reverse=True,
    )

    selected = []
    selected_states = set()
    selected_events = set()
    selected_ids = set()

    def add_article(article):

        if len(selected) >= REQUIRED_STORIES:
            return False

        if article.id in selected_ids:
            return False

        fingerprint = article.event_fingerprint

        if fingerprint in selected_events:
            return False

        selected.append(article)
        selected_ids.add(article.id)
        selected_events.add(fingerprint)

        state = normalize_state(article.state)

        if state:
            selected_states.add(state)

        return True

    # PASS 1:
    # Exceptional national stories can override state diversity.
    exceptional_national = [
        article
        for article in eligible
        if is_exceptional_national_story(article)
    ]

    for article in exceptional_national:

        add_article(article)

        if len(selected) == REQUIRED_STORIES:
            return selected, len(eligible)

    # PASS 2:
    # Prefer distinct Indian states.
    for article in eligible:

        if len(selected) >= REQUIRED_STORIES:
            break

        state = normalize_state(article.state)

        if not state:
            continue

        if state in selected_states:
            continue

        add_article(article)

    # PASS 3:
    # Fill remaining positions with the strongest available
    # stories, even when a state has already been represented.
    for article in eligible:

        if len(selected) >= REQUIRED_STORIES:
            break

        add_article(article)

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
            REQUIRED_STORIES - len(episode.stories),
        ),

        "stories": [
            {
                "position": item.position,
                "article": article_payload(item.article),
            }
            for item in episode.stories
        ],
    }


def load_episode(
    db: Session,
    episode_id: int,
):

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
            NewsArticle.verification_status
            == verification_status.strip()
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
def get_eligible_stories(
    db: Session = Depends(get_database),
):

    now = datetime.utcnow()

    articles = (
        db.query(NewsArticle)
        .filter(
            NewsArticle.verification_status == "auto_verified",
            NewsArticle.extraction_status == "completed",
            NewsArticle.importance_score >= MINIMUM_IMPORTANCE_SCORE,
            NewsArticle.source_reliability_score >= MINIMUM_SOURCE_RELIABILITY,
            NewsArticle.duplicate_of_id.is_(None),
            NewsArticle.event_fingerprint.isnot(None),
            NewsArticle.event_date.isnot(None),
        )
        .order_by(NewsArticle.importance_score.desc())
        .all()
    )

    return [
        candidate_payload(article, now)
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
            detail="Article not found.",
        )

    return candidate_payload(
        article,
        datetime.utcnow(),
    )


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
        ),
    )


# ==================================================
# SELECTION DIAGNOSTICS
# ==================================================

@router.get("/diagnostics")
def get_selection_diagnostics(
    limit: int = Query(default=30, ge=1, le=100),
    db: Session = Depends(get_database),
):
    """
    Explain why scored/extracted articles are not qualifying.
    Read-only endpoint: does not modify article or episode data.
    """
    from collections import Counter

    now = datetime.utcnow()
    articles = (
        db.query(NewsArticle)
        .filter(NewsArticle.importance_score.isnot(None))
        .order_by(NewsArticle.importance_score.desc())
        .all()
    )

    reason_counts = Counter()
    status_counts = Counter()
    inspected = []

    for article in articles:
        reasons = eligibility_reasons(article, now)
        status_counts[
            f"verification_status={article.verification_status or 'missing'}"
        ] += 1
        status_counts[
            f"extraction_status={article.extraction_status or 'missing'}"
        ] += 1

        if not reasons:
            status_counts["fully_eligible"] += 1
        else:
            for reason in reasons:
                reason_counts[reason] += 1

        inspected.append({
            "article_id": article.id,
            "title": article.title,
            "importance_score": article.importance_score,
            "source_reliability_score": article.source_reliability_score,
            "verification_status": article.verification_status,
            "extraction_status": article.extraction_status,
            "extraction_confidence": article.extraction_confidence,
            "state": article.state,
            "category": article.category,
            "event_date": (
                article.event_date.isoformat()
                if article.event_date else None
            ),
            "event_date_evidence_present": bool(article.event_date_evidence),
            "event_fingerprint_present": bool(article.event_fingerprint),
            "published_at": (
                article.published_at.isoformat()
                if article.published_at else None
            ),
            "eligibility_reasons": reasons,
        })

    return {
        "total_scored_articles": len(articles),
        "fully_eligible_count": status_counts.get("fully_eligible", 0),
        "reason_counts": dict(reason_counts.most_common()),
        "pipeline_status_counts": dict(status_counts),
        "articles": inspected[:limit],
        "note": (
            "Read-only diagnostics. No thresholds, verification states, "
            "or article records were changed."
        ),
    }


# ==================================================
# AUTOMATIC EPISODE GENERATION
# ==================================================

@router.post("/episodes/generate")
@router.post("/episodes")
def generate_episode(
    db: Session = Depends(get_database),
):

    today = date.today()

    selected, eligible_count = select_top_five(db)

    existing_episode = (
        db.query(Episode)
        .filter(Episode.edition_date == today)
        .first()
    )

    try:

        if existing_episode is not None:

            episode: Episode = existing_episode

            # Replace today's automatic selection only.
            # Historical episodes remain untouched.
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

        for position, article in enumerate(
            selected,
            start=1,
        ):

            episode.stories.append(
                EpisodeStory(
                    article_id=article.id,
                    position=position,
                )
            )

        if len(selected) == REQUIRED_STORIES:

            validate_story_set(selected)

            episode.status = "ready"

            message = (
                "Five eligible stories selected automatically."
            )

        else:

            episode.status = "insufficient_stories"

            message = (
                f"Only {len(selected)} of {REQUIRED_STORIES} "
                "required stories qualified. "
                "No weak stories were added."
            )

        episode.approved_at = None

        db.commit()

        updated = load_episode(
            db,
            episode.id,
        )

        if updated is None:

            raise HTTPException(
                status_code=500,
                detail=(
                    "Episode was saved but could not be reloaded."
                ),
            )

        return {
            "status": updated.status,
            "message": message,
            "eligible_story_count": eligible_count,
            "selected_story_count": len(selected),
            "required_story_count": REQUIRED_STORIES,
            "shortage": max(
                0,
                REQUIRED_STORIES - len(selected),
            ),
            "episode": episode_payload(updated),
        }

    except Exception:

        db.rollback()

        raise


# ==================================================
# GET ALL EPISODES
# ==================================================

@router.get("/episodes")
def get_episodes(
    db: Session = Depends(get_database),
):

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

@router.get("/episodes/{episode_id}")
def get_episode(
    episode_id: int,
    db: Session = Depends(get_database),
):

    episode = load_episode(
        db,
        episode_id,
    )

    if episode is None:

        raise HTTPException(
            status_code=404,
            detail="Episode not found.",
        )

    return episode_payload(episode)


# ==================================================
# RETIRED MANUAL STORY SELECTION
# ==================================================

@router.put("/episodes/{episode_id}/stories")
def retired_manual_story_selection(
    episode_id: int,
):

    raise HTTPException(
        status_code=410,
        detail=(
            "Manual story selection has been retired. "
            "Use POST /selection/episodes/generate."
        ),
    )


# ==================================================
# RETIRED MANUAL EPISODE APPROVAL
# ==================================================

@router.post("/episodes/{episode_id}/approve")
def retired_episode_approval(
    episode_id: int,
):

    raise HTTPException(
        status_code=410,
        detail=(
            "Manual episode approval has been retired. "
            "Episodes become ready automatically when five "
            "eligible stories pass all selection checks."
        ),
    )
