import json
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.database import get_database
from app.news.collector import RSS_FEEDS, collect_news
from app.news.classification import REGIONS, CATEGORIES, classify_article
from app.news.models import NewsArticle

router = APIRouter(prefix="/news/collection", tags=["News Collection"])

class CollectionRequest(BaseModel):
    publishers: list[str] = Field(default_factory=lambda: list(RSS_FEEDS))
    region: str = "All India"
    geography_mode: Literal["state_only","state_plus_national"] = "state_only"
    categories: list[str] = Field(default_factory=list)
    window_hours: int = Field(default=24, ge=1, le=168)

def validate(payload):
    if not payload.publishers: raise HTTPException(422, "Select at least one publisher.")
    unknown = sorted(set(payload.publishers)-set(RSS_FEEDS))
    if unknown: raise HTTPException(422, f"Unknown publisher(s): {', '.join(unknown)}")
    if payload.region != "All India" and payload.region not in REGIONS: raise HTTPException(422, "Invalid state or Union Territory.")
    invalid = sorted(set(payload.categories)-set(CATEGORIES))
    if invalid: raise HTTPException(422, f"Unknown category: {', '.join(invalid)}")

def matches(result,payload):
    if payload.categories and result["category"] not in payload.categories: return False
    if payload.region == "All India": return True
    if payload.region in result["regions"]: return True
    return payload.geography_mode == "state_plus_national" and result["geo_scope"] == "national" and result["national_impact"]

@router.get("/options")
def options():
    return {"publishers":list(RSS_FEEDS),"regions":["All India"]+REGIONS,"categories":CATEGORIES,
        "time_windows":[6,12,24,48,72,168],
        "default":{"publishers":list(RSS_FEEDS),"region":"All India","geography_mode":"state_only","categories":[],"window_hours":24}}

@router.post("/preview")
def preview(payload: CollectionRequest):
    validate(payload)
    try:
        items=collect_news(payload.publishers,payload.window_hours)
        return {"status":"preview","publishers_checked":payload.publishers,"articles_discovered":len(items),
            "note":"Geography and category matches are counted during collection after classification."}
    except Exception as exc: raise HTTPException(502,f"Collection preview failed: {exc}") from exc

@router.post("/run")
def run_collection(payload: CollectionRequest, db: Session=Depends(get_database)):
    validate(payload)
    try:
        items=collect_news(payload.publishers,payload.window_hours)
        saved=duplicates=rejected=review=classified=0
        publisher_results={name:{"discovered":0,"saved":0,"filtered_out":0} for name in payload.publishers}
        for item in items:
            source=item["source"]; publisher_results[source]["discovered"]+=1
            if db.query(NewsArticle.id).filter(NewsArticle.url==item["url"]).first():
                duplicates+=1; continue
            result=classify_article(item); classified+=1
            if not matches(result,payload):
                rejected+=1; publisher_results[source]["filtered_out"]+=1; continue
            if result["confidence"] < 0.45: review+=1
            db.add(NewsArticle(title=item["title"],url=item["url"],source=source,summary=item.get("summary"),
                published_at=item.get("published_at"),latest_update_at=item.get("latest_update_at"),
                state=result["state"],ai_state=result["state"],detected_states=json.dumps(result["regions"]),
                geo_scope=result["geo_scope"],location_status="needs_review" if result["confidence"]<0.75 else "ai_classified",
                location_source="collection_llm",location_review_note=result["reason"],category=result["category"],
                extraction_status="pending",verification_status="pending",meaningful_update="unknown"))
            saved+=1; publisher_results[source]["saved"]+=1
        db.commit()
        return {"status":"success","articles_discovered":len(items),"articles_classified":classified,"saved":saved,
            "duplicates_skipped":duplicates,"filtered_out":rejected,"flagged_for_location_review":review,
            "publisher_results":publisher_results,"filters":payload.model_dump(),
            "message":f"Saved {saved} matching articles; skipped {duplicates} duplicates and filtered out {rejected}."}
    except Exception as exc:
        db.rollback()
        raise HTTPException(503,f"Filtered collection failed: {exc}") from exc
