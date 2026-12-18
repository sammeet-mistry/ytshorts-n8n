
from datetime import date, time, datetime, timedelta, timezone
from threading import Lock

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Query
)
from sqlalchemy.orm import Session
from sqlalchemy import and_, or_

from app.database import get_database, SessionLocal
from app.news.models import NewsArticle, EpisodeStory
from app.news.collector import collect_all_news
from app.news.scoring import (
    analyze_articles_batch,
    calculate_relative_scores,
)
from app.news.extraction import extract_article_batch


router = APIRouter(prefix="/news", tags=["News Engine"])


# ==================================================
# SCORING STATUS
# ==================================================

scoring_status = {
    "status": "idle",
    "stage": "idle",
    "total_analyzed": 0,
    "total_scored": 0,
    "batches_completed": 0,
    "remaining_to_analyze": None,
    "total_in_pool": 0,
    "batch_size": 5,
    "error": None,
    "last_invalidation_reason": None,
}

scoring_lock = Lock()


# ==================================================
# EXTRACTION STATUS
# ==================================================

extraction_status = {
    "status": "idle",
    "total_extracted": 0,
    "batches_completed": 0,
    "remaining_unextracted": None,
    "batch_size": 2,
    "stop_requested": False,
    "error": None,
}

extraction_lock = Lock()


# ==================================================
# WORKER CHECKS
# ==================================================

def scoring_is_running():
    with scoring_lock:
        return scoring_status["status"] == "running"


def extraction_is_running():
    with extraction_lock:
        return extraction_status["status"] == "running"


def ensure_dataset_can_change():
    if scoring_is_running():
        raise HTTPException(
            status_code=409,
            detail="Scoring is running. Wait before changing the article pool.",
        )

    if extraction_is_running():
        raise HTTPException(
            status_code=409,
            detail="Extraction is running. Wait before changing the article pool.",
        )


# ==================================================
# SCORE INVALIDATION
# ==================================================

def invalidate_all_article_scores(db: Session, reason: str):
    """
    Clear all analytical dimensions and final relative scores.

    The entire pool must be analysed and ranked again after
    an article-pool or scoring-input change.
    """

    db.query(NewsArticle).update(
        {
            NewsArticle.public_impact_score: None,
            NewsArticle.significance_score: None,
            NewsArticle.recency_score: None,
            NewsArticle.source_reliability_score: None,
            NewsArticle.audience_interest_score: None,
            NewsArticle.importance_score: None,
            NewsArticle.scoring_reason: None,
        },
        synchronize_session=False,
    )

    total = db.query(NewsArticle).count()

    with scoring_lock:
        scoring_status.update({
            "status": "idle",
            "stage": "analysis_pending",
            "total_analyzed": 0,
            "total_scored": 0,
            "batches_completed": 0,
            "remaining_to_analyze": total,
            "total_in_pool": total,
            "error": None,
            "last_invalidation_reason": reason,
        })


# ==================================================
# ANALYSE ONE BATCH
# ==================================================

def process_analysis_batch(db: Session, batch_size: int = 5):

    articles = (
        db.query(NewsArticle)
        .filter(
            NewsArticle.public_impact_score.is_(None)
        )
        .order_by(NewsArticle.collected_at.asc())
        .limit(batch_size)
        .all()
    )

    if not articles:
        remaining = (
            db.query(NewsArticle)
            .filter(
                NewsArticle.public_impact_score.is_(None)
            )
            .count()
        )

        return {
            "articles_analyzed": 0,
            "remaining_to_analyze": remaining,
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
            "category": article.category,
        }
        for article in articles
    ]

    results = analyze_articles_batch(article_data)

    if len(results) != len(articles):
        raise ValueError("Analysis result count mismatch.")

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

        article.scoring_reason = result.get("scoring_reason")

    db.commit()

    remaining = (
        db.query(NewsArticle)
        .filter(
            NewsArticle.public_impact_score.is_(None)
        )
        .count()
    )

    return {
        "articles_analyzed": len(articles),
        "remaining_to_analyze": remaining,
    }


# ==================================================
# GLOBAL RELATIVE RANKING
# ==================================================

def finalize_relative_scoring(db: Session):
    """
    This runs only after every article has been analysed.

    All articles are ranked together, not batch by batch.
    """

    articles = (
        db.query(NewsArticle)
        .filter(
            NewsArticle.public_impact_score.isnot(None),
            NewsArticle.significance_score.isnot(None),
            NewsArticle.recency_score.isnot(None),
            NewsArticle.source_reliability_score.isnot(None),
            NewsArticle.audience_interest_score.isnot(None),
        )
        .all()
    )

    total_articles = db.query(NewsArticle).count()

    if len(articles) != total_articles:
        raise ValueError(
            "Cannot perform relative ranking. "
            f"Only {len(articles)} of {total_articles} articles "
            "have completed analysis."
        )

    calculate_relative_scores(articles)

    db.commit()

    return len(articles)


# ==================================================
# AUTOMATIC TWO-STAGE SCORING WORKER
# ==================================================

def run_automatic_scoring(batch_size: int = 5):

    try:
        # STAGE 1: Analyse the entire pool.
        while True:

            db = SessionLocal()

            try:
                result = process_analysis_batch(
                    db,
                    batch_size,
                )

                analysed = result["articles_analyzed"]
                remaining = result["remaining_to_analyze"]

            finally:
                db.close()

            with scoring_lock:
                scoring_status["total_analyzed"] += analysed
                scoring_status["remaining_to_analyze"] = remaining

                if analysed > 0:
                    scoring_status["batches_completed"] += 1

            if remaining == 0:
                break

            if analysed == 0:
                raise RuntimeError(
                    "Analysis stopped while articles remained unanalysed."
                )

        # STAGE 2: Compare and rank the complete pool.
        with scoring_lock:
            scoring_status["stage"] = "relative_ranking"

        db = SessionLocal()

        try:
            ranked_count = finalize_relative_scoring(db)
        finally:
            db.close()

        with scoring_lock:
            scoring_status.update({
                "status": "completed",
                "stage": "completed",
                "total_scored": ranked_count,
                "remaining_to_analyze": 0,
            })

    except Exception as error:
        with scoring_lock:
            scoring_status["status"] = "failed"
            scoring_status["stage"] = "failed"
            scoring_status["error"] = str(error)


# ==================================================
# START AUTOMATIC SCORING
# ==================================================

@router.post("/score/all")
def start_automatic_scoring(
    background_tasks: BackgroundTasks,
    batch_size: int = Query(default=5, ge=1, le=5),
    db: Session = Depends(get_database),
):

    if extraction_is_running():
        raise HTTPException(
            status_code=409,
            detail="Wait for extraction to finish before scoring.",
        )

    with scoring_lock:

        if scoring_status["status"] == "running":
            return {
                "status": "already_running",
                "message": "Scoring is already running.",
            }

        total = db.query(NewsArticle).count()

        if total == 0:
            return {
                "status": "completed",
                "message": "There are no articles to analyse.",
                "total_articles": 0,
            }

        analysed = (
            db.query(NewsArticle)
            .filter(
                NewsArticle.public_impact_score.isnot(None)
            )
            .count()
        )

        # If all articles have already been analysed and ranked,
        # do not repeat an unnecessary run.
        completed = (
            db.query(NewsArticle)
            .filter(
                NewsArticle.importance_score.isnot(None)
            )
            .count()
        )

        if analysed == total and completed == total:
            return {
                "status": "completed",
                "message": "The complete article pool is already ranked.",
                "total_articles": total,
            }

        scoring_status.update({
            "status": "running",
            "stage": "analysis",
            "total_analyzed": analysed,
            "total_scored": 0,
            "batches_completed": 0,
            "remaining_to_analyze": total - analysed,
            "total_in_pool": total,
            "batch_size": batch_size,
            "error": None,
        })

    background_tasks.add_task(
        run_automatic_scoring,
        batch_size,
    )

    return {
        "status": "started",
        "stage": "analysis",
        "batch_size": batch_size,
        "total_articles": total,
        "message": (
            "All articles will be analysed first. "
            "Relative ranking will begin only after analysis finishes."
        ),
    }


# ==================================================
# SCORING PROGRESS
# ==================================================

@router.get("/score/progress")
def get_scoring_progress():

    with scoring_lock:
        return dict(scoring_status)


# ==================================================
# MANUAL SCORING
# ==================================================

@router.post("/score")
def score_news(
    batch_size: int = Query(default=5, ge=1, le=5),
    db: Session = Depends(get_database),
):

    if scoring_is_running():
        raise HTTPException(
            status_code=409,
            detail="Automatic scoring is already running.",
        )

    if extraction_is_running():
        raise HTTPException(
            status_code=409,
            detail="Wait for extraction to finish before scoring.",
        )

    try:
        result = process_analysis_batch(db, batch_size)

        remaining = result["remaining_to_analyze"]

        ranked_count = None

        if remaining == 0:
            ranked_count = finalize_relative_scoring(db)

        return {
            "status": "success",
            "stage": (
                "relative_ranking_completed"
                if ranked_count is not None
                else "analysis"
            ),
            "articles_analyzed": result["articles_analyzed"],
            "remaining_to_analyze": remaining,
            "relative_ranking_completed": ranked_count is not None,
            "total_articles_ranked": ranked_count,
        }

    except Exception as error:
        db.rollback()

        raise HTTPException(
            status_code=503,
            detail=f"Scoring failed: {str(error)}",
        )


# ==================================================
# COLLECT NEWS
# ==================================================

@router.post("/collect")
def collect_news(db: Session = Depends(get_database)):

    ensure_dataset_can_change()

    try:
        articles = collect_all_news()

        saved = 0
        updated = 0
        duplicates = 0

        scoring_fields = (
            "title",
            "source",
            "summary",
            "published_at",
            "latest_update_at",
        )

        scoring_inputs_changed = False

        for article in articles:

            existing = (
                db.query(NewsArticle)
                .filter(
                    NewsArticle.url == article["url"]
                )
                .first()
            )

            if existing:
                duplicates += 1
                changed = False

                for field in scoring_fields:
                    incoming = article.get(field)

                    if (
                        incoming is not None
                        and getattr(existing, field) != incoming
                    ):
                        setattr(existing, field, incoming)
                        changed = True

                if changed:
                    updated += 1
                    scoring_inputs_changed = True

                continue

            db.add(
                NewsArticle(
                    title=article["title"],
                    url=article["url"],
                    source=article.get("source"),
                    summary=article.get("summary"),
                    published_at=article.get("published_at"),
                    latest_update_at=article.get("latest_update_at"),
                    verification_status="pending",
                    meaningful_update="unknown",
                    extraction_status="pending",
                )
            )

            saved += 1
            scoring_inputs_changed = True

        if scoring_inputs_changed:
            db.flush()

            invalidate_all_article_scores(
                db,
                reason="Collection added or updated article data.",
            )

        db.commit()

        return {
            "status": "success",
            "articles_found": len(articles),
            "saved": saved,
            "updated": updated,
            "duplicates_skipped": duplicates,
            "scores_invalidated": scoring_inputs_changed,
        }

    except HTTPException:
        raise

    except Exception as error:
        db.rollback()

        raise HTTPException(
            status_code=500,
            detail=f"News collection failed: {str(error)}",
        )


# ==================================================
# EXTRACTION HELPER
# ==================================================

def process_extraction_batch(db: Session, batch_size: int = 2):

    articles = (
        db.query(NewsArticle)
        .filter(
            NewsArticle.extraction_status == "pending"
        )
        .order_by(NewsArticle.collected_at.asc())
        .limit(batch_size)
        .all()
    )

    if not articles:
        remaining = (
            db.query(NewsArticle)
            .filter(
                NewsArticle.extraction_status == "pending"
            )
            .count()
        )

        return {
            "articles_extracted": 0,
            "remaining_unextracted": remaining,
        }

    article_data = [
        {
            "title": article.title,
            "url": article.url,
            "source": article.source,
            "summary": article.summary,
            "published_at": article.published_at,
            "latest_update_at": article.latest_update_at,
        }
        for article in articles
    ]

    results = extract_article_batch(article_data)

    if len(results) != len(articles):
        raise ValueError(
            f"Expected {len(articles)} extraction results, "
            f"received {len(results)}."
        )

    scoring_inputs_changed = False

    for article, result in zip(articles, results):

        new_state = result.get("state")
        new_city = result.get("city")
        new_category = result.get("category")

        if (
            article.state != new_state
            or article.city != new_city
            or article.category != new_category
        ):
            scoring_inputs_changed = True

        article.state = new_state
        article.city = new_city
        article.district = result.get("district")
        article.category = new_category

        article.event_description = result.get(
            "event_description"
        )

        article.location_reason = result.get(
            "location_reason"
        )

        article.extraction_confidence = result.get(
            "extraction_confidence"
        )

        extracted_date = result.get("event_date")

        article.event_date = (
            date.fromisoformat(extracted_date)
            if extracted_date else None
        )

        extracted_time = result.get("event_time")

        article.event_time = (
            time.fromisoformat(extracted_time)
            if extracted_time else None
        )

        article.event_timezone = result.get("event_timezone")

        if not article.event_time:
            article.event_timezone = None

        article.event_date_evidence = result.get(
            "event_date_evidence"
        )

        article.event_time_evidence = result.get(
            "event_time_evidence"
        )

        article.event_at = None
        article.extraction_status = "completed"

    if scoring_inputs_changed:
        db.flush()

        invalidate_all_article_scores(
            db,
            reason="Extraction changed article location or category.",
        )

    db.commit()

    remaining = (
        db.query(NewsArticle)
        .filter(
            NewsArticle.extraction_status == "pending"
        )
        .count()
    )

    return {
        "articles_extracted": len(articles),
        "remaining_unextracted": remaining,
    }


# ==================================================
# AUTOMATIC EXTRACTION WORKER
# ==================================================

def run_automatic_extraction(batch_size: int = 2):

    try:
        while True:

            with extraction_lock:
                if extraction_status["stop_requested"]:
                    extraction_status["status"] = "stopped"
                    break

            db = SessionLocal()

            try:
                result = process_extraction_batch(
                    db,
                    batch_size,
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

                stop_requested = extraction_status["stop_requested"]

            if stop_requested:
                with extraction_lock:
                    extraction_status["status"] = "stopped"
                break

            if extracted == 0 or remaining == 0:
                with extraction_lock:
                    extraction_status["status"] = "completed"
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
    db: Session = Depends(get_database),
):

    if scoring_is_running():
        raise HTTPException(
            status_code=409,
            detail="Wait for scoring to finish before extraction.",
        )

    with extraction_lock:

        if extraction_status["status"] == "running":
            return {
                "status": "already_running",
                "message": "Automatic extraction is already running.",
            }

        remaining = (
            db.query(NewsArticle)
            .filter(
                NewsArticle.extraction_status == "pending"
            )
            .count()
        )

        if remaining == 0:
            return {
                "status": "completed",
                "remaining_unextracted": 0,
            }

        extraction_status.update({
            "status": "running",
            "total_extracted": 0,
            "batches_completed": 0,
            "remaining_unextracted": remaining,
            "batch_size": batch_size,
            "stop_requested": False,
            "error": None,
        })

    background_tasks.add_task(
        run_automatic_extraction,
        batch_size,
    )

    return {
        "status": "started",
        "batch_size": batch_size,
        "articles_remaining": remaining,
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
                "message": "No extraction worker is currently running.",
            }

        extraction_status["stop_requested"] = True

        return {
            "status": "stop_requested",
            "message": (
                "The current batch will finish before extraction stops."
            ),
        }


# ==================================================
# MANUAL EXTRACTION
# ==================================================

@router.post("/extract")
def extract_news(
    batch_size: int = Query(default=2, ge=1, le=5),
    db: Session = Depends(get_database),
):

    try:
        if scoring_is_running():
            raise HTTPException(
                status_code=409,
                detail="Wait for scoring to finish before extraction.",
            )

        with extraction_lock:
            if extraction_status["status"] == "running":
                raise HTTPException(
                    status_code=409,
                    detail="Automatic extraction is already running.",
                )

        result = process_extraction_batch(db, batch_size)

        return {
            "status": "success",
            "articles_extracted": result["articles_extracted"],
            "remaining_unextracted": result["remaining_unextracted"],
            "batch_size": batch_size,
        }

    except HTTPException:
        raise

    except Exception as error:
        db.rollback()

        raise HTTPException(
            status_code=503,
            detail=f"Extraction failed: {str(error)}",
        )


# ==================================================
# GET ALL NEWS
# ==================================================

@router.get("/")
def get_news(
    limit: int = Query(default=50, ge=1, le=200),
    hours: int | None = Query(default=None, ge=1, le=720),
    db: Session = Depends(get_database),
):

    query = db.query(NewsArticle)

    if hours is not None:
        cutoff = (
            datetime.now(timezone.utc).replace(tzinfo=None)
            - timedelta(hours=hours)
        )

        query = query.filter(
            or_(
                NewsArticle.published_at >= cutoff,
                NewsArticle.latest_update_at >= cutoff,
                and_(
                    NewsArticle.published_at.is_(None),
                    NewsArticle.latest_update_at.is_(None),
                    NewsArticle.collected_at >= cutoff,
                ),
            )
        )

    articles = (
        query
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
            "verification_status": article.verification_status,
        }
        for article in articles
    ]


# ==================================================
# TIME-BASED NEWS CLEANUP
# ==================================================

def cleanup_cutoff(hours: int) -> datetime:
    return (
        datetime.now(timezone.utc).replace(tzinfo=None)
        - timedelta(hours=hours)
    )


def older_than_query(db: Session, hours: int):
    cutoff = cleanup_cutoff(hours)

    return db.query(NewsArticle).filter(
        or_(
            and_(
                NewsArticle.latest_update_at.isnot(None),
                NewsArticle.latest_update_at < cutoff,
                or_(
                    NewsArticle.published_at.is_(None),
                    NewsArticle.published_at < cutoff,
                ),
            ),
            and_(
                NewsArticle.latest_update_at.is_(None),
                or_(
                    NewsArticle.published_at < cutoff,
                    and_(
                        NewsArticle.published_at.is_(None),
                        NewsArticle.collected_at < cutoff,
                    ),
                ),
            ),
        )
    )


@router.get("/cleanup/preview")
def preview_news_cleanup(
    older_than_hours: int = Query(default=24, ge=1, le=8760),
    db: Session = Depends(get_database),
):

    protected_ids = db.query(
        EpisodeStory.article_id
    ).distinct()

    eligible_query = older_than_query(
        db,
        older_than_hours,
    ).filter(
        ~NewsArticle.id.in_(protected_ids)
    )

    protected_count = older_than_query(
        db,
        older_than_hours,
    ).filter(
        NewsArticle.id.in_(protected_ids)
    ).count()

    return {
        "older_than_hours": older_than_hours,
        "cutoff": cleanup_cutoff(older_than_hours).isoformat(),
        "deletable_articles": eligible_query.count(),
        "protected_episode_articles": protected_count,
        "message": "Articles linked to generated episodes are protected.",
    }


@router.delete("/cleanup")
def cleanup_news(
    older_than_hours: int = Query(default=24, ge=1, le=8760),
    confirm: bool = Query(default=False),
    db: Session = Depends(get_database),
):

    ensure_dataset_can_change()

    if not confirm:
        raise HTTPException(
            status_code=400,
            detail="Set confirm=true after reviewing the cleanup preview.",
        )

    protected_ids = db.query(
        EpisodeStory.article_id
    ).distinct()

    query = older_than_query(
        db,
        older_than_hours,
    ).filter(
        ~NewsArticle.id.in_(protected_ids)
    )

    deleted_count = query.delete(
        synchronize_session=False
    )

    if deleted_count > 0:
        invalidate_all_article_scores(
            db,
            reason=(
                f"Cleanup deleted {deleted_count} articles "
                f"older than {older_than_hours} hours."
            ),
        )

    db.commit()

    return {
        "status": "success",
        "deleted_articles": deleted_count,
        "older_than_hours": older_than_hours,
        "scores_invalidated": deleted_count > 0,
        "remaining_articles_to_analyse": (
            db.query(NewsArticle).count()
            if deleted_count > 0 else 0
        ),
        "message": (
            f"Deleted {deleted_count} old articles. "
            "Episode-linked articles were preserved."
        ),
    }


# ==================================================
# GET TOP RANKED NEWS
# ==================================================

@router.get("/top")
def get_top_news(
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_database),
):

    articles = (
        db.query(NewsArticle)
        .filter(
            NewsArticle.importance_score.isnot(None)
        )
        .order_by(
            NewsArticle.importance_score.desc()
        )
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
            "scoring_reason": article.scoring_reason,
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
        .filter(
            NewsArticle.importance_score.isnot(None)
        )
        .count()
    )

    analysed = (
        db.query(NewsArticle)
        .filter(
            NewsArticle.public_impact_score.isnot(None)
        )
        .count()
    )

    extracted = (
        db.query(NewsArticle)
        .filter(
            NewsArticle.extraction_status == "completed"
        )
        .count()
    )

    unextracted = (
        db.query(NewsArticle)
        .filter(
            NewsArticle.extraction_status == "pending"
        )
        .count()
    )

    return {
        "total_articles": total,
        "analysed_articles": analysed,
        "scored_articles": scored,
        "unanalysed_articles": total - analysed,
        "unscored_articles": total - scored,
        "extracted_articles": extracted,
        "unextracted_articles": unextracted,
    }
