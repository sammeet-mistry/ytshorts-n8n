import os
import re
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import quote_plus

import requests
import feedparser
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_database
from app.news.models import NewsArticle

router = APIRouter(prefix="/trending", tags=["Trending Intelligence"])
HTTP_HEADERS = {"User-Agent": "IndiaIn5Stories/1.0 (news research dashboard)"}


def _utc_naive(value: Optional[datetime]):
    if value is None:
        return None
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def article_trending_metrics(article: NewsArticle, now=None):
    now = now or datetime.utcnow()
    published = _utc_naive(article.published_at)
    updated = _utc_naive(article.latest_update_at)
    timestamps = [item for item in (published, updated) if item is not None]
    latest = max(timestamps) if timestamps else None
    age_hours = max(0.0, (now - latest).total_seconds() / 3600) if latest else None
    recency_score = 30.0 * max(0.0, 1.0 - (age_hours or 24.0) / 24.0)
    coverage_count = max(1, int(article.corroborating_source_count or 0))
    coverage_score = 25.0 * min(coverage_count / 5.0, 1.0)
    audience_score = 20.0 * min(max(int(article.audience_interest_score or 0), 0) / 100.0, 1.0)
    editorial_score = 15.0 * min(max(int(article.importance_score or 0), 0) / 100.0, 1.0)
    update_score = 10.0 if updated and published and updated > published and (now - updated).total_seconds() <= 21600 else 0.0
    score = round(min(100.0, recency_score + coverage_score + audience_score + editorial_score + update_score), 1)
    return {
        "trending_score": score,
        "trending_signal": "estimated_proxy",
        "trending_components": {
            "recency": round(recency_score, 1),
            "publisher_coverage": round(coverage_score, 1),
            "audience_interest_model": round(audience_score, 1),
            "editorial_importance": round(editorial_score, 1),
            "recent_update": round(update_score, 1),
        },
        "article_age_hours": round(age_hours, 1) if age_hours is not None else None,
        "publisher_coverage_count": coverage_count,
        "article_views": None,
        "article_views_status": "not_publicly_available",
        "search_interest": None,
        "search_interest_status": "not_connected",
        "social_engagement": None,
        "social_engagement_status": "not_connected",
    }


@router.get("/articles")
def get_trending_articles(limit: int = 200, db: Session = Depends(get_database)):
    limit = max(1, min(limit, 500))
    articles = db.query(NewsArticle).order_by(NewsArticle.collected_at.desc()).limit(limit).all()
    now = datetime.utcnow()
    results = []
    for article in articles:
        item = {
            "id": article.id, "title": article.title, "url": article.url,
            "source": article.source, "summary": article.summary,
            "state": article.state, "city": article.city, "category": article.category,
            "published_at": article.published_at.isoformat() if article.published_at else None,
            "latest_update_at": article.latest_update_at.isoformat() if article.latest_update_at else None,
            "importance_score": article.importance_score,
            "audience_interest_score": article.audience_interest_score,
            "verification_status": article.verification_status,
            "extraction_status": article.extraction_status,
            "corroborating_source_count": article.corroborating_source_count or 0,
        }
        item.update(article_trending_metrics(article, now))
        results.append(item)
    results.sort(key=lambda item: (item["trending_score"], item["importance_score"] or 0), reverse=True)
    return {
        "total": len(results),
        "ranking_type": "editorial_and_recency_proxy",
        "articles": results,
        "limitations": [
            "Publisher page views are private unless the publisher shares analytics.",
            "External provider metrics are fetched on demand for an individual article.",
            "A trend score is not an article view count.",
        ],
    }


def _gdelt_coverage(title: str):
    query = quote_plus(f'"{title[:180]}"')
    url = f"https://api.gdeltproject.org/api/v2/doc/doc?query={query}&mode=timelinevol&format=json&timespan=7d"
    try:
        response = requests.get(url, headers=HTTP_HEADERS, timeout=12)
        response.raise_for_status()
        payload = response.json()
        timeline = payload.get("timeline", [])
        points = []
        for series in timeline:
            for point in series.get("data", []):
                points.append({"date": point.get("date"), "value": point.get("value")})
        total = sum(float(p["value"] or 0) for p in points)
        return {"status": "measured", "label": "GDELT news coverage volume", "total": round(total, 2), "timeline": points, "source": "GDELT"}
    except Exception as exc:
        return {"status": "unavailable", "label": "GDELT news coverage volume", "reason": str(exc)[:180], "source": "GDELT"}


def _reddit_discussion(title: str):
    try:
        response = requests.get(
            "https://www.reddit.com/search.json",
            params={"q": title[:180], "sort": "new", "t": "week", "limit": 25, "type": "link"},
            headers=HTTP_HEADERS, timeout=12,
        )
        response.raise_for_status()
        children = response.json().get("data", {}).get("children", [])
        posts = []
        for child in children:
            data = child.get("data", {})
            posts.append({
                "title": data.get("title"),
                "subreddit": data.get("subreddit"),
                "score": data.get("score"),
                "comments": data.get("num_comments"),
                "url": "https://www.reddit.com" + data.get("permalink", ""),
                "created_utc": data.get("created_utc"),
            })
        return {
            "status": "measured", "source": "Reddit",
            "post_count": len(posts),
            "upvotes": sum(int(p["score"] or 0) for p in posts),
            "comments": sum(int(p["comments"] or 0) for p in posts),
            "posts": posts[:10],
        }
    except Exception as exc:
        return {"status": "unavailable", "source": "Reddit", "reason": str(exc)[:180]}


def _google_trends_signal(title: str):
    """Match article terms against Google's public India trending-search RSS feed."""
    try:
        feed = feedparser.parse("https://trends.google.com/trending/rss?geo=IN")
        terms = {word.lower() for word in re.findall(r"[A-Za-z0-9]{4,}", title)}
        matches = []
        for entry in feed.entries:
            trend = entry.get("title", "")
            trend_terms = {word.lower() for word in re.findall(r"[A-Za-z0-9]{4,}", trend)}
            overlap = terms & trend_terms
            if overlap:
                matches.append({
                    "query": trend,
                    "approx_traffic": entry.get("ht_approx_traffic"),
                    "matched_terms": sorted(overlap),
                })
        return {
            "status": "measured" if matches else "no_match",
            "source": "Google Trends India daily trending searches",
            "matched_queries": matches[:10],
            "note": "This matches the article title against currently trending India searches; it is not a historical per-article search-volume series.",
        }
    except Exception as exc:
        return {"status": "unavailable", "source": "Google Trends", "reason": str(exc)[:180]}


def _youtube_views(title: str):
    key = os.getenv("YOUTUBE_API_KEY")
    if not key:
        return {"status": "not_configured", "source": "YouTube", "reason": "Add YOUTUBE_API_KEY to backend/.env to enable YouTube search metrics."}
    try:
        search = requests.get(
            "https://www.googleapis.com/youtube/v3/search",
            params={"part": "snippet", "q": title[:160], "type": "video", "maxResults": 10, "key": key},
            timeout=12,
        )
        search.raise_for_status()
        ids = [item["id"]["videoId"] for item in search.json().get("items", [])]
        if not ids:
            return {"status": "measured", "source": "YouTube", "video_count": 0, "views": 0, "videos": []}
        stats = requests.get(
            "https://www.googleapis.com/youtube/v3/videos",
            params={"part": "statistics,snippet", "id": ",".join(ids), "key": key},
            timeout=12,
        )
        stats.raise_for_status()
        videos = []
        for item in stats.json().get("items", []):
            snippet, metrics = item.get("snippet", {}), item.get("statistics", {})
            videos.append({
                "title": snippet.get("title"),
                "channel": snippet.get("channelTitle"),
                "views": int(metrics.get("viewCount", 0)),
                "likes": int(metrics.get("likeCount", 0)) if "likeCount" in metrics else None,
                "url": f"https://www.youtube.com/watch?v={item['id']}",
            })
        return {"status": "measured", "source": "YouTube", "video_count": len(videos), "views": sum(v["views"] for v in videos), "videos": videos}
    except Exception as exc:
        return {"status": "unavailable", "source": "YouTube", "reason": str(exc)[:180]}


@router.get("/analytics/{article_id}")
def get_article_analytics(article_id: int, db: Session = Depends(get_database)):
    article = db.query(NewsArticle).filter(NewsArticle.id == article_id).first()
    if not article:
        raise HTTPException(status_code=404, detail="Article not found")
    title = re.sub(r"\s+", " ", article.title).strip()
    return {
        "article_id": article.id,
        "title": article.title,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "metrics": {
            "publisher_views": {"status": "not_publicly_available", "value": None, "note": "Publisher analytics are private; no view count is inferred."},
            "gdelt": _gdelt_coverage(title),
            "reddit": _reddit_discussion(title),
            "youtube": _youtube_views(title),
            "google_trends": _google_trends_signal(title),
        },
        "methodology": "GDELT measures matching news coverage, Reddit measures matching public posts and discussion, and YouTube measures views on matching videos. These are separate signals and are not combined into a fake article-view count.",
    }
}
