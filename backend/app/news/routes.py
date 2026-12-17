
from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.database import get_database
from app.news.collector import collect_all_news
from app.news.models import NewsArticle
from app.news.scoring import score_articles_batch


router = APIRouter(
    prefix="/news",
    tags=["News Collection"]
)


@router.post("/collect")
def collect_news(db: Session = Depends(get_database)):
    articles = collect_all_news()

    saved = 0
    duplicates = 0
    errors = []

    for article in articles:
        try:
            existing = db.query(NewsArticle).filter(
                NewsArticle.url == article["url"]
            ).first()

            if existing:
                duplicates += 1
                continue

            with db.begin_nested():
                new_article = NewsArticle(**article)
                db.add(new_article)
                db.flush()

            saved += 1

        except IntegrityError:
            duplicates += 1

        except Exception as error:
            errors.append({
                "title": article.get("title"),
                "error": str(error)
            })

    db.commit()

    return {
        "status": "success",
        "articles_found": len(articles),
        "articles_saved": saved,
        "duplicates_skipped": duplicates,
        "articles_scored": 0,
        "message": "Collection complete. Run /news/score separately.",
        "errors": errors
    }


@router.post("/score")
def score_news(
    batch_size: int = Query(default=5, ge=1, le=10),
    db: Session = Depends(get_database)
):
    articles = db.query(NewsArticle).filter(
        NewsArticle.importance_score.is_(None)
    ).order_by(
        NewsArticle.collected_at.asc()
    ).limit(batch_size).all()

    if not articles:
        return {
            "status": "success",
            "message": "No unscored articles found.",
            "articles_scored": 0
        }

    article_data = [
        {
            "title": article.title,
            "source": article.source,
            "summary": article.summary,
            "published_at": str(article.published_at),
            "latest_update_at": str(article.latest_update_at)
        }
        for article in articles
    ]

    try:
        results = score_articles_batch(article_data)

        for article, scores in zip(articles, results):
            article.public_impact_score = scores["public_impact_score"]
            article.significance_score = scores["significance_score"]
            article.recency_score = scores["recency_score"]
            article.source_reliability_score = scores["source_reliability_score"]
            article.audience_interest_score = scores["audience_interest_score"]
            article.importance_score = scores["importance_score"]
            article.scoring_reason = scores["scoring_reason"]

        db.commit()

        return {
            "status": "success",
            "articles_scored": len(results),
            "remaining_unscored": db.query(NewsArticle).filter(
                NewsArticle.importance_score.is_(None)
            ).count()
        }

    except Exception as error:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail=f"Batch scoring failed: {str(error)}"
        )


@router.get("/")
def get_news(db: Session = Depends(get_database)):
    return db.query(NewsArticle).order_by(
        NewsArticle.collected_at.desc()
    ).limit(100).all()


@router.get("/top")
def get_top_news(db: Session = Depends(get_database)):
    return db.query(NewsArticle).filter(
        NewsArticle.importance_score.isnot(None)
    ).order_by(
        NewsArticle.importance_score.desc()
    ).limit(20).all()
