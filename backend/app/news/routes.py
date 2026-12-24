
from datetime import date, datetime, time, timedelta
from threading import Lock

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Query
)
from sqlalchemy.orm import Session, aliased
from sqlalchemy import or_

from app.database import get_database, SessionLocal
from app.news.models import NewsArticle, EpisodeStory, StoryScript
from app.news.collector import collect_all_news
from app.news.scoring import score_articles_batch
from app.news.extraction import extract_article_batch


router = APIRouter(prefix="/news", tags=["News Engine"])


# ==================================================
# SCORING STATUS
# ==================================================

scoring_status = {
    "status": "idle",
    "total_scored": 0,
    "total_to_process": 0,
    "batches_completed": 0,
    "remaining_unscored": None,
    "progress_percent": 0,
    "batch_size": 5,
    "stop_requested": False,
    "error": None
}

scoring_lock = Lock()
scoring_execution_lock = Lock()


# ==================================================
# EXTRACTION STATUS
# ==================================================

extraction_status = {
    "status": "idle",
    "total_extracted": 0,
    "total_to_process": 0,
    "batches_completed": 0,
    "remaining_unextracted": None,
    "progress_percent": 0,
    "batch_size": 2,
    "stop_requested": False,
    "error": None
}

extraction_lock = Lock()


# ==================================================
# SCORING HELPER
# ==================================================

def process_scoring_batch(db: Session, batch_size: int = 5):

    articles = (
        db.query(NewsArticle)
        .filter(NewsArticle.importance_score.is_(None))
        .order_by(NewsArticle.collected_at.asc())
        .limit(batch_size)
        .all()
    )

    if not articles:
        remaining = (
            db.query(NewsArticle)
            .filter(NewsArticle.importance_score.is_(None))
            .count()
        )

        return {
            "articles_scored": 0,
            "remaining_unscored": remaining
        }

    article_data = [
        {
            "title": article.title,
            "source": article.source,
            "summary": article.summary,
            "published_at": article.published_at,
            "latest_update_at": article.latest_update_at,
            "state": article.state,
            "city": article.city,
            "category": article.category
        }
        for article in articles
    ]

    results = score_articles_batch(article_data)

    if len(results) != len(articles):
        raise ValueError("Scoring result count mismatch.")

    for article, result in zip(articles, results):

        article.public_impact_score = result["public_impact_score"]
        article.significance_score = result["significance_score"]
        article.recency_score = result["recency_score"]

        article.source_reliability_score = result[
            "source_reliability_score"
        ]

        article.audience_interest_score = result[
            "audience_interest_score"
        ]

        article.importance_score = result["importance_score"]
        article.scoring_reason = result.get("scoring_reason")

    db.commit()

    remaining = (
        db.query(NewsArticle)
        .filter(NewsArticle.importance_score.is_(None))
        .count()
    )

    return {
        "articles_scored": len(articles),
        "remaining_unscored": remaining
    }


# ==================================================
# AUTOMATIC SCORING WORKER
# ==================================================

def run_automatic_scoring(batch_size: int = 5):

    try:

        while True:

            with scoring_lock:
                if scoring_status["stop_requested"]:
                    scoring_status["status"] = "stopped"
                    break

            db = SessionLocal()

            try:
                result = process_scoring_batch(db, batch_size)

                scored = result["articles_scored"]
                remaining = result["remaining_unscored"]

            finally:
                db.close()

            with scoring_lock:

                scoring_status["total_scored"] += scored

                if scored > 0:
                    scoring_status["batches_completed"] += 1

                scoring_status["remaining_unscored"] = remaining
                total = scoring_status["total_to_process"]
                processed = scoring_status["total_scored"]
                scoring_status["progress_percent"] = (
                    100 if total == 0
                    else min(100, round(processed / total * 100, 1))
                )
                stop_requested = scoring_status["stop_requested"]

            if stop_requested:
                with scoring_lock:
                    scoring_status["status"] = "stopped"
                break

            if scored == 0 or remaining == 0:
                break

        with scoring_lock:
            if scoring_status["status"] == "running":
                scoring_status["status"] = "completed"
                scoring_status["progress_percent"] = 100

    except Exception as error:

        with scoring_lock:
            scoring_status["status"] = "failed"
            scoring_status["error"] = str(error)

    finally:
        scoring_execution_lock.release()


# ==================================================
# START AUTOMATIC SCORING
# ==================================================

@router.post("/score/all")
def start_automatic_scoring(
    background_tasks: BackgroundTasks,
    batch_size: int = Query(default=5, ge=1, le=5),
    db: Session = Depends(get_database)
):

    with scoring_lock:

        if scoring_status["status"] == "running":
            return {
                "status": "already_running",
                "message": "Automatic scoring is already running."
            }

        remaining = (
            db.query(NewsArticle)
            .filter(NewsArticle.importance_score.is_(None))
            .count()
        )

        if remaining == 0:
            scoring_status.update({
                "status": "completed",
                "total_scored": 0,
                "total_to_process": 0,
                "batches_completed": 0,
                "remaining_unscored": 0,
                "progress_percent": 100,
                "batch_size": batch_size,
                "stop_requested": False,
                "error": None
            })
            return {
                "status": "completed",
                "remaining_unscored": 0
            }

        if not scoring_execution_lock.acquire(blocking=False):
            raise HTTPException(
                status_code=409,
                detail="A scoring operation is already running."
            )

        scoring_status.update({
            "status": "running",
            "total_scored": 0,
            "total_to_process": remaining,
            "batches_completed": 0,
            "remaining_unscored": remaining,
            "progress_percent": 0,
            "batch_size": batch_size,
            "stop_requested": False,
            "error": None
        })

    background_tasks.add_task(
        run_automatic_scoring,
        batch_size
    )

    return {
        "status": "started",
        "batch_size": batch_size,
        "articles_remaining": remaining
    }


# ==================================================
# SCORING PROGRESS
# ==================================================

@router.get("/score/progress")
def get_scoring_progress():

    with scoring_lock:
        return dict(scoring_status)


# ==================================================
# STOP AUTOMATIC SCORING
# ==================================================

@router.post("/score/stop")
def stop_automatic_scoring():

    with scoring_lock:
        if scoring_status["status"] != "running":
            return {
                "status": scoring_status["status"],
                "message": "No scoring worker is currently running."
            }

        scoring_status["stop_requested"] = True

        return {
            "status": "stop_requested",
            "message": "The current scoring batch will finish before stopping."
        }


# ==================================================
# MANUAL SCORING
# ==================================================

@router.post("/score")
def score_news(
    batch_size: int = Query(default=2, ge=1, le=5),
    db: Session = Depends(get_database)
):

    acquired = scoring_execution_lock.acquire(blocking=False)
    if not acquired:
        raise HTTPException(
            status_code=409,
            detail="A scoring operation is already running."
        )

    try:
        result = process_scoring_batch(db, batch_size)

        return {
            "status": "success",
            "articles_scored": result["articles_scored"],
            "remaining_unscored": result["remaining_unscored"],
            "batch_size": batch_size
        }

    except Exception as error:

        db.rollback()

        raise HTTPException(
            status_code=503,
            detail=f"Scoring failed: {str(error)}"
        )

    finally:
        scoring_execution_lock.release()


# ==================================================
# COLLECT NEWS
# ==================================================

@router.post("/collect")
def collect_news(db: Session = Depends(get_database)):

    try:

        articles = collect_all_news()

        saved = 0
        duplicates = 0

        for article in articles:

            existing = (
                db.query(NewsArticle)
                .filter(NewsArticle.url == article["url"])
                .first()
            )

            if existing:
                duplicates += 1
                continue

            news_article = NewsArticle(
                title=article["title"],
                url=article["url"],
                source=article.get("source"),
                summary=article.get("summary"),
                published_at=article.get("published_at"),
                latest_update_at=article.get("latest_update_at"),
                verification_status="pending",
                meaningful_update="unknown",
                extraction_status="pending"
            )

            db.add(news_article)
            saved += 1

        db.commit()

        return {
            "status": "success",
            "articles_found": len(articles),
            "saved": saved,
            "duplicates_skipped": duplicates,
            "articles_scored": 0,
            "articles_extracted": 0
        }

    except Exception as error:

        db.rollback()

        raise HTTPException(
            status_code=500,
            detail=f"News collection failed: {str(error)}"
        )


# ==================================================
# EXTRACTION HELPER
# ==================================================

def process_extraction_batch(db: Session, batch_size: int = 2):

    articles = (
        db.query(NewsArticle)
        .filter(NewsArticle.extraction_status == "pending")
        .order_by(NewsArticle.collected_at.asc())
        .limit(batch_size)
        .all()
    )

    if not articles:

        remaining = (
            db.query(NewsArticle)
            .filter(NewsArticle.extraction_status == "pending")
            .count()
        )

        return {
            "articles_extracted": 0,
            "remaining_unextracted": remaining
        }

    article_data = [
        {
            "title": article.title,
            "url": article.url,
            "source": article.source,
            "summary": article.summary,
            "published_at": article.published_at,
            "latest_update_at": article.latest_update_at
        }
        for article in articles
    ]

    results = extract_article_batch(article_data)

    if len(results) != len(articles):
        raise ValueError(
            f"Expected {len(articles)} extraction results, "
            f"but received {len(results)}."
        )

    for article, result in zip(articles, results):

        extracted_state = result.get("state")
        article.state = extracted_state or article.state
        article.ai_state = extracted_state or article.ai_state
        existing_states = []
        try:
            existing_states = __import__("json").loads(article.detected_states or "[]")
        except (TypeError, ValueError):
            existing_states = []
        if extracted_state and extracted_state not in existing_states:
            existing_states.append(extracted_state)
        article.detected_states = __import__("json").dumps(existing_states)
        if article.geo_scope in (None, "", "unknown") and extracted_state:
            article.geo_scope = "state"
        article.location_status = (
            "ai_classified"
            if extracted_state and (result.get("extraction_confidence") or 0) >= 0.75
            else article.location_status or "needs_review"
        )
        article.location_source = result.get("state_detection_method") or article.location_source
        article.city = result.get("city")
        article.district = result.get("district")
        article.category = result.get("category")

        article.event_description = result.get(
            "event_description"
        )

        article.location_reason = result.get(
            "location_reason"
        )

        article.extraction_confidence = result.get(
            "extraction_confidence"
        )

        # EVENT DATE
        extracted_date = result.get("event_date")

        article.event_date = (
            date.fromisoformat(extracted_date)
            if extracted_date else None
        )

        # EVENT TIME
        extracted_time = result.get("event_time")

        article.event_time = (
            time.fromisoformat(extracted_time)
            if extracted_time else None
        )

        # TIMEZONE
        article.event_timezone = result.get("event_timezone")

        if not article.event_time:
            article.event_timezone = None

        # EVIDENCE
        article.event_date_evidence = result.get(
            "event_date_evidence"
        )

        article.event_time_evidence = result.get(
            "event_time_evidence"
        )

        # Do not use fake midnight timestamps.
        article.event_at = None

        article.extraction_status = "completed"

    db.commit()

    remaining = (
        db.query(NewsArticle)
        .filter(NewsArticle.extraction_status == "pending")
        .count()
    )

    return {
        "articles_extracted": len(articles),
        "remaining_unextracted": remaining
    }


# ==================================================
# AUTOMATIC EXTRACTION WORKER
# ==================================================

def run_automatic_extraction(batch_size: int = 2):

    try:

        while True:

            # Check stop request before starting another batch.
            with extraction_lock:

                if extraction_status["stop_requested"]:
                    extraction_status["status"] = "stopped"
                    break

            db = SessionLocal()

            try:

                result = process_extraction_batch(
                    db,
                    batch_size
                )

                extracted = result["articles_extracted"]
                remaining = result["remaining_unextracted"]

            finally:
                db.close()

            with extraction_lock:

                extraction_status["total_extracted"] += extracted

                if extracted > 0:
                    extraction_status["batches_completed"] += 1

                extraction_status["remaining_unextracted"] = remaining
                total = extraction_status["total_to_process"]
                processed = extraction_status["total_extracted"]
                extraction_status["progress_percent"] = (
                    100 if total == 0
                    else min(100, round(processed / total * 100, 1))
                )

                stop_requested = extraction_status["stop_requested"]

            if stop_requested:
                with extraction_lock:
                    extraction_status["status"] = "stopped"
                break

            if extracted == 0 or remaining == 0:
                with extraction_lock:
                    extraction_status["status"] = "completed"
                    extraction_status["progress_percent"] = 100
                break

    except Exception as error:

        with extraction_lock:
            extraction_status["status"] = "failed"
            extraction_status["error"] = str(error)


# ==================================================
# START AUTOMATIC EXTRACTION
# ==================================================

@router.post("/extract/all")
def start_automatic_extraction(
    background_tasks: BackgroundTasks,
    batch_size: int = Query(default=2, ge=1, le=5),
    db: Session = Depends(get_database)
):

    with extraction_lock:

        if extraction_status["status"] == "running":
            return {
                "status": "already_running",
                "message": "Automatic extraction is already running."
            }

        remaining = (
            db.query(NewsArticle)
            .filter(NewsArticle.extraction_status == "pending")
            .count()
        )

        if remaining == 0:
            extraction_status.update({
                "status": "completed",
                "total_extracted": 0,
                "total_to_process": 0,
                "batches_completed": 0,
                "remaining_unextracted": 0,
                "progress_percent": 100,
                "batch_size": batch_size,
                "stop_requested": False,
                "error": None
            })
            return {
                "status": "completed",
                "message": "All articles have already been extracted.",
                "remaining_unextracted": 0
            }

        extraction_status.update({
            "status": "running",
            "total_extracted": 0,
            "total_to_process": remaining,
            "batches_completed": 0,
            "remaining_unextracted": remaining,
            "progress_percent": 0,
            "batch_size": batch_size,
            "stop_requested": False,
            "error": None
        })

    background_tasks.add_task(
        run_automatic_extraction,
        batch_size
    )

    return {
        "status": "started",
        "message": "Automatic extraction started.",
        "batch_size": batch_size,
        "articles_remaining": remaining
    }


# ==================================================
# EXTRACTION PROGRESS
# ==================================================

@router.get("/extract/progress")
def get_extraction_progress():

    with extraction_lock:
        return dict(extraction_status)


# ==================================================
# STOP AUTOMATIC EXTRACTION
# ==================================================

@router.post("/extract/stop")
def stop_automatic_extraction():

    with extraction_lock:

        if extraction_status["status"] != "running":
            return {
                "status": extraction_status["status"],
                "message": "No extraction worker is currently running."
            }

        extraction_status["stop_requested"] = True

        return {
            "status": "stop_requested",
            "message": (
                "The current batch will finish before extraction stops."
            )
        }


# ==================================================
# MANUAL EXTRACTION
# ==================================================

@router.post("/extract")
def extract_news(
    batch_size: int = Query(default=2, ge=1, le=5),
    db: Session = Depends(get_database)
):

    try:

        with extraction_lock:
            if extraction_status["status"] == "running":
                raise HTTPException(
                    status_code=409,
                    detail="Automatic extraction is already running."
                )

        result = process_extraction_batch(db, batch_size)

        return {
            "status": "success",
            "articles_extracted": result["articles_extracted"],
            "remaining_unextracted": result["remaining_unextracted"],
            "batch_size": batch_size
        }

    except HTTPException:
        raise

    except Exception as error:

        db.rollback()

        raise HTTPException(
            status_code=503,
            detail=f"Extraction failed: {str(error)}"
        )



# ==================================================
# NEWSROOM RETENTION / CLEANUP
# ==================================================

from sqlalchemy import exists, func


def _old_news_query(db: Session, hours: int):
    cutoff = datetime.utcnow() - timedelta(hours=hours)
    age_reference = func.coalesce(
        NewsArticle.latest_update_at,
        NewsArticle.published_at,
        NewsArticle.collected_at,
    )
    protected_reference = (
        exists().where(EpisodeStory.article_id == NewsArticle.id)
        | exists().where(StoryScript.article_id == NewsArticle.id)
        | exists().where(NewsArticle.duplicate_of_id == NewsArticle.id)
    )
    return db.query(NewsArticle).filter(
        age_reference < cutoff,
        ~protected_reference,
    )


@router.get("/cleanup/preview")
def preview_old_news(
    hours: int = Query(..., ge=1, le=24),
    db: Session = Depends(get_database),
):
    if hours not in (6, 12, 24):
        raise HTTPException(status_code=400, detail="Hours must be 6, 12 or 24.")

    cutoff = datetime.utcnow() - timedelta(hours=hours)
    age_reference = func.coalesce(
        NewsArticle.latest_update_at,
        NewsArticle.published_at,
        NewsArticle.collected_at,
    )
    protected_reference = (
        exists().where(EpisodeStory.article_id == NewsArticle.id)
        | exists().where(StoryScript.article_id == NewsArticle.id)
        | exists().where(NewsArticle.duplicate_of_id == NewsArticle.id)
    )
    return {
        "hours": hours,
        "cutoff": cutoff.isoformat(),
        "eligible_for_deletion": _old_news_query(db, hours).count(),
        "protected_in_editions": db.query(NewsArticle).filter(
            age_reference < cutoff,
            protected_reference,
        ).count(),
    }


@router.delete("/cleanup")
def delete_old_news(
    hours: int = Query(..., ge=1, le=24),
    db: Session = Depends(get_database),
):
    if hours not in (6, 12, 24):
        raise HTTPException(status_code=400, detail="Hours must be 6, 12 or 24.")

    try:
        article_ids = [
            article_id
            for (article_id,) in _old_news_query(db, hours)
            .with_entities(NewsArticle.id)
            .all()
        ]
        deleted_count = len(article_ids)
        if article_ids:
            db.query(NewsArticle).filter(
                NewsArticle.id.in_(article_ids)
            ).delete(synchronize_session=False)
        db.commit()
        return {
            "status": "success",
            "deleted": deleted_count,
            "message": f"Deleted {deleted_count} articles older than {hours} hours.",
        }
    except Exception as error:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail=f"News cleanup failed: {error}",
        )


# ==================================================
# DELETE ALL UNLINKED NEWS (EDITION-SAFE)
# ==================================================

def _all_unprotected_news_query(db: Session):
    # Preserve articles used by an edition/script and both sides of
    # duplicate relationships so no foreign-key references are orphaned.
    duplicate_article = aliased(NewsArticle)
    protected_reference = (
        exists().where(EpisodeStory.article_id == NewsArticle.id)
        | exists().where(StoryScript.article_id == NewsArticle.id)
        | NewsArticle.duplicate_of_id.isnot(None)
        | exists().where(duplicate_article.duplicate_of_id == NewsArticle.id)
    )
    return db.query(NewsArticle).filter(~protected_reference)


@router.get("/cleanup/all/preview")
def preview_delete_all_news(db: Session = Depends(get_database)):
    total = db.query(NewsArticle).count()
    eligible = _all_unprotected_news_query(db).count()
    return {
        "total_articles": total,
        "eligible_for_deletion": eligible,
        "protected_articles": total - eligible,
        "message": "Articles linked to editions, scripts, or duplicate relationships are protected.",
    }


@router.delete("/cleanup/all")
def delete_all_unlinked_news(db: Session = Depends(get_database)):
    try:
        article_ids = [
            article_id
            for (article_id,) in _all_unprotected_news_query(db)
            .with_entities(NewsArticle.id)
            .all()
        ]
        deleted_count = len(article_ids)
        if article_ids:
            db.query(NewsArticle).filter(
                NewsArticle.id.in_(article_ids)
            ).delete(synchronize_session=False)
        db.commit()
        return {
            "status": "success",
            "deleted": deleted_count,
            "protected": db.query(NewsArticle).count(),
            "message": f"Deleted {deleted_count} unlinked news articles. Articles used in editions or scripts were protected.",
        }
    except Exception as error:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail=f"Delete all news failed: {error}",
        )


# ==================================================
# DATABASE-WIDE NEWS SEARCH
# ==================================================

@router.get("/search")
def search_news(
    q: str = Query(default="", max_length=300),
    state: str | None = Query(default=None, max_length=100),
    city: str | None = Query(default=None, max_length=100),
    category: str | None = Query(default=None, max_length=100),
    source: str | None = Query(default=None, max_length=200),
    verification_status: str | None = Query(default=None, max_length=30),
    min_score: int | None = Query(default=None, ge=0, le=100),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_database),
):
    """
    Search the complete news database, not just the latest 200 articles.
    Text search covers headline, summary, extracted event description,
    publisher and geographic/category metadata.
    """
    query = db.query(NewsArticle)

    if q and q.strip():
        term = f"%{q.strip()}%"
        query = query.filter(or_(
            NewsArticle.title.ilike(term),
            NewsArticle.summary.ilike(term),
            NewsArticle.event_description.ilike(term),
            NewsArticle.source.ilike(term),
            NewsArticle.state.ilike(term),
            NewsArticle.city.ilike(term),
            NewsArticle.district.ilike(term),
            NewsArticle.category.ilike(term),
        ))

    if state:
        query = query.filter(NewsArticle.state.ilike(f"%{state.strip()}%"))
    if city:
        query = query.filter(NewsArticle.city.ilike(f"%{city.strip()}%"))
    if category:
        query = query.filter(NewsArticle.category.ilike(f"%{category.strip()}%"))
    if source:
        query = query.filter(NewsArticle.source.ilike(f"%{source.strip()}%"))
    if verification_status:
        query = query.filter(
            NewsArticle.verification_status == verification_status.strip()
        )
    if min_score is not None:
        query = query.filter(NewsArticle.importance_score >= min_score)
    if date_from:
        query = query.filter(NewsArticle.published_at >= date_from)
    if date_to:
        query = query.filter(NewsArticle.published_at < datetime.combine(date_to + timedelta(days=1), datetime.min.time()))

    total = query.count()
    articles = (
        query.order_by(
            NewsArticle.importance_score.desc().nullslast(),
            NewsArticle.published_at.desc().nullslast(),
            NewsArticle.collected_at.desc(),
        )
        .offset(offset)
        .limit(limit)
        .all()
    )

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(articles) < total,
        "articles": [
            {
                "id": article.id,
                "title": article.title,
                "summary": article.summary,
                "event_description": article.event_description,
                "source": article.source,
                "url": article.url,
                "published_at": article.published_at,
                "latest_update_at": article.latest_update_at,
                "event_date": article.event_date,
                "state": article.state,
                "city": article.city,
                "district": article.district,
                "category": article.category,
                "importance_score": article.importance_score,
                "scoring_reason": article.scoring_reason,
                "verification_status": article.verification_status,
                "verification_notes": article.verification_notes,
                "corroborating_source_count": (
                    article.corroborating_source_count or 0
                ),
                "extraction_status": article.extraction_status,
            }
            for article in articles
        ],
    }


# ==================================================
# GET ALL NEWS
# ==================================================

@router.get("/")
def get_news(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_database)
):

    articles = (
        db.query(NewsArticle)
        .order_by(NewsArticle.collected_at.desc())
        .limit(limit)
        .all()
    )

    return [
        {
            "id": article.id,
            "title": article.title,
            "source": article.source,
            "url": article.url,
            "published_at": article.published_at,
            "latest_update_at": article.latest_update_at,
            "event_date": article.event_date,
            "event_time": article.event_time,
            "event_timezone": article.event_timezone,
            "event_date_evidence": article.event_date_evidence,
            "event_time_evidence": article.event_time_evidence,
            "state": article.state,
            "city": article.city,
            "district": article.district,
            "category": article.category,
            "importance_score": article.importance_score,
            "extraction_status": article.extraction_status,
            "verification_status": article.verification_status
        }
        for article in articles
    ]


# ==================================================
# GET TOP SCORED NEWS
# ==================================================

@router.get("/top")
def get_top_news(
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_database)
):

    articles = (
        db.query(NewsArticle)
        .filter(NewsArticle.importance_score.isnot(None))
        .order_by(NewsArticle.importance_score.desc())
        .limit(limit)
        .all()
    )

    return [
        {
            "id": article.id,
            "title": article.title,
            "source": article.source,
            "state": article.state,
            "city": article.city,
            "category": article.category,
            "importance_score": article.importance_score,
            "scoring_reason": article.scoring_reason
        }
        for article in articles
    ]


# ==================================================
# NEWS STATISTICS
# ==================================================

@router.get("/stats")
def news_stats(db: Session = Depends(get_database)):

    total = db.query(NewsArticle).count()

    scored = (
        db.query(NewsArticle)
        .filter(NewsArticle.importance_score.isnot(None))
        .count()
    )

    extracted = (
        db.query(NewsArticle)
        .filter(NewsArticle.extraction_status == "completed")
        .count()
    )

    unextracted = (
        db.query(NewsArticle)
        .filter(NewsArticle.extraction_status == "pending")
        .count()
    )

    return {
        "total_articles": total,
        "scored_articles": scored,
        "unscored_articles": total - scored,
        "extracted_articles": extracted,
        "unextracted_articles": unextracted
    }
