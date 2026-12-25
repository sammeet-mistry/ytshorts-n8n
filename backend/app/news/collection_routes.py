import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_database
from app.news.classification import CATEGORIES, REGIONS, classify_article
from app.news.collector import RSS_FEEDS, collect_news
from app.news.models import NewsArticle


router = APIRouter(prefix="/news/collection", tags=["News Collection"])


class CollectionRequest(BaseModel):
    publishers: list[str] = Field(default_factory=lambda: list(RSS_FEEDS))
    region: str = "All India"
    geography_mode: Literal["state_only", "state_plus_national"] = "state_only"
    categories: list[str] = Field(default_factory=list)
    window_hours: int = Field(default=24, ge=1, le=168)


def validate(payload: CollectionRequest) -> None:
    if not payload.publishers:
        raise HTTPException(422, "Select at least one publisher.")

    unknown_publishers = sorted(set(payload.publishers) - set(RSS_FEEDS))
    if unknown_publishers:
        raise HTTPException(
            422,
            f"Unknown publisher(s): {', '.join(unknown_publishers)}",
        )

    if payload.region != "All India" and payload.region not in REGIONS:
        raise HTTPException(422, "Invalid state or Union Territory.")

    invalid_categories = sorted(set(payload.categories) - set(CATEGORIES))
    if invalid_categories:
        raise HTTPException(
            422,
            f"Unknown category: {', '.join(invalid_categories)}",
        )


def matches(result: dict, payload: CollectionRequest) -> bool:
    if payload.categories and result["category"] not in payload.categories:
        return False

    if payload.region == "All India":
        return True

    # A multi-state story is eligible for every state in its validated list.
    if payload.region in result["regions"]:
        return True

    return (
        payload.geography_mode == "state_plus_national"
        and result["geo_scope"] == "national"
        and result["national_impact"]
    )


@router.get("/options")
def options():
    return {
        "publishers": list(RSS_FEEDS),
        "regions": ["All India"] + REGIONS,
        "categories": CATEGORIES,
        "time_windows": [6, 12, 24, 48, 72, 168],
        "default": {
            "publishers": list(RSS_FEEDS),
            "region": "All India",
            "geography_mode": "state_only",
            "categories": [],
            "window_hours": 24,
        },
    }


@router.post("/preview")
def preview(payload: CollectionRequest):
    validate(payload)
    try:
        items = collect_news(payload.publishers, payload.window_hours)
        fetched = sum(
            1 for item in items if item.get("article_text_status") == "fetched"
        )
        return {
            "status": "preview",
            "publishers_checked": payload.publishers,
            "articles_discovered": len(items),
            "article_bodies_read": fetched,
            "article_body_fallbacks": len(items) - fetched,
            "note": (
                "State and category matches are confirmed during collection "
                "after AI classification. Articles whose full text cannot be "
                "read are classified cautiously from their RSS information "
                "and flagged for location review if saved."
            ),
        }
    except Exception as exc:
        raise HTTPException(502, f"Collection preview failed: {exc}") from exc


@router.post("/run")
def run_collection(
    payload: CollectionRequest,
    db: Session = Depends(get_database),
):
    validate(payload)

    try:
        items = collect_news(payload.publishers, payload.window_hours)
    except Exception as exc:
        raise HTTPException(502, f"News feeds could not be collected: {exc}") from exc

    saved = duplicates = rejected = review = classified = classification_failed = 0
    article_bodies_read = sum(
        1 for item in items if item.get("article_text_status") == "fetched"
    )
    publisher_results = {
        name: {
            "discovered": 0,
            "saved": 0,
            "filtered_out": 0,
            "classification_failed": 0,
        }
        for name in payload.publishers
    }

    for item in items:
        source = item.get("source")
        if source not in publisher_results:
            continue

        publisher_results[source]["discovered"] += 1
        url = item.get("url")
        if not url:
            rejected += 1
            publisher_results[source]["filtered_out"] += 1
            continue

        if db.query(NewsArticle.id).filter(NewsArticle.url == url).first():
            duplicates += 1
            continue

        try:
            result = classify_article(item)
            classified += 1
        except Exception:
            classification_failed += 1
            publisher_results[source]["classification_failed"] += 1
            # Never guess a state. A failed classification is skipped so it
            # cannot leak into a state-specific collection.
            continue

        if not matches(result, payload):
            rejected += 1
            publisher_results[source]["filtered_out"] += 1
            continue

        # RSS-only classification is retained as a fallback, but always
        # surfaced for manual review rather than treated as fully verified.
        article_body_unavailable = item.get("article_text_status") != "fetched"
        needs_review = (
            result["confidence"] < 0.75
            or not result["regions"]
            or article_body_unavailable
        )
        if needs_review:
            review += 1

        db.add(
            NewsArticle(
                title=item["title"],
                url=url,
                source=source,
                summary=item.get("summary"),
                published_at=item.get("published_at"),
                latest_update_at=item.get("latest_update_at"),
                state=result["state"],
                ai_state=result["state"],
                detected_states=json.dumps(result["regions"]),
                geo_scope=result["geo_scope"],
                location_status="needs_review" if needs_review else "ai_classified",
                location_source="collection_llm",
                location_review_note=result["reason"],
                category=result["category"],
                extraction_status="pending",
                verification_status="pending",
                meaningful_update="unknown",
            )
        )
        saved += 1
        publisher_results[source]["saved"] += 1

    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(503, f"Could not save collected articles: {exc}") from exc

    return {
        "status": "success",
        "articles_discovered": len(items),
        "article_bodies_read": article_bodies_read,
        "article_body_fallbacks": len(items) - article_bodies_read,
        "articles_classified": classified,
        "saved": saved,
        "duplicates_skipped": duplicates,
        "filtered_out": rejected,
        "classification_failed": classification_failed,
        "flagged_for_location_review": review,
        "publisher_results": publisher_results,
        "filters": payload.model_dump(),
        "message": (
            f"Saved {saved} matching articles; skipped {duplicates} duplicates, "
            f"filtered out {rejected}, and could not classify {classification_failed}."
        ),
    }
