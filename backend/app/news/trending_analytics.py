
import re
import time
from datetime import datetime, timezone
from urllib.parse import quote_plus

import feedparser
import requests
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_database
from app.news.models import NewsArticle


router = APIRouter(prefix="/trending", tags=["Trending Intelligence"])

HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; IndiaIn5Stories/1.0; news research dashboard)"
    )
}

ANALYTICS_CACHE = {}
ANALYTICS_CACHE_TTL = 15 * 60


def _google_news_rss(query: str):
    url = (
        "https://news.google.com/rss/search?q="
        + quote_plus(query)
        + "&hl=en-IN&gl=IN&ceid=IN:en"
    )

    feed = feedparser.parse(url)

    return [
        {
            "title": entry.get("title"),
            "url": entry.get("link"),
            "published": entry.get("published"),
        }
        for entry in feed.entries[:10]
    ]


def _gdelt_coverage(title: str):
    try:
        response = requests.get(
            "https://api.gdeltproject.org/api/v2/doc/doc",
            params={
                "query": f'"{title[:160]}"',
                "mode": "timelinevol",
                "format": "json",
                "timespan": "7d",
            },
            headers=HTTP_HEADERS,
            timeout=10,
        )

        if response.status_code == 429:
            raise requests.HTTPError(
                "GDELT rate limit (429). Try again later."
            )

        response.raise_for_status()
        payload = response.json()

        points = [
            {
                "date": point.get("date"),
                "value": point.get("value"),
            }
            for series in payload.get("timeline", [])
            for point in series.get("data", [])
        ]

        total = sum(float(point["value"] or 0) for point in points)

        return {
            "status": "measured",
            "label": "GDELT news coverage volume",
            "total": round(total, 2),
            "timeline": points,
            "source": "GDELT",
        }

    except Exception as exc:
        reason = str(exc)[:180]

        try:
            fallback = _google_news_rss(f'"{title[:140]}"')

            if fallback:
                return {
                    "status": "fallback",
                    "label": "Matching Google News coverage",
                    "total": len(fallback),
                    "articles": fallback,
                    "source": "Google News RSS",
                    "note": (
                        "GDELT was unavailable; this is a count of "
                        "matching RSS results, not an equivalent "
                        "GDELT volume metric."
                    ),
                    "provider_issue": reason,
                }

        except Exception:
            pass

        status = (
            "rate_limited"
            if "429" in reason
            else "unavailable"
        )

        return {
            "status": status,
            "label": "News coverage volume",
            "reason": reason,
            "source": "GDELT",
        }


def _reddit_discussion(title: str):
    try:
        response = requests.get(
            "https://www.reddit.com/search.json",
            params={
                "q": title[:160],
                "sort": "new",
                "t": "week",
                "limit": 25,
                "type": "link",
            },
            headers=HTTP_HEADERS,
            timeout=8,
        )

        if response.status_code == 429:
            raise requests.HTTPError("Reddit rate limit (429).")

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
                "url": (
                    "https://www.reddit.com"
                    + data.get("permalink", "")
                ),
                "created_utc": data.get("created_utc"),
            })

        return {
            "status": "measured",
            "source": "Reddit",
            "post_count": len(posts),
            "upvotes": sum(
                int(post["score"] or 0) for post in posts
            ),
            "comments": sum(
                int(post["comments"] or 0) for post in posts
            ),
            "posts": posts[:10],
        }

    except Exception as exc:
        reason = str(exc)[:180]

        try:
            results = _google_news_rss(
                f'site:reddit.com "{title[:120]}"'
            )

            if results:
                return {
                    "status": "fallback",
                    "source": "Google News indexed Reddit pages",
                    "post_count": len(results),
                    "posts": [
                        {
                            "title": item["title"],
                            "url": item["url"],
                            "subreddit": None,
                            "score": None,
                            "comments": None,
                        }
                        for item in results
                    ],
                    "note": (
                        "These are indexed discussion links only. "
                        "Reddit upvotes and comment counts are "
                        "unavailable from this fallback."
                    ),
                    "provider_issue": reason,
                }

        except Exception:
            pass

        status = (
            "rate_limited"
            if "429" in reason
            else "blocked"
            if "403" in reason
            else "unavailable"
        )

        return {
            "status": status,
            "source": "Reddit",
            "reason": reason,
        }


def _google_trends_signal(title: str):
    try:
        feed = feedparser.parse(
            "https://trends.google.com/trending/rss?geo=IN"
        )

        terms = {
            word.lower()
            for word in re.findall(r"[A-Za-z0-9]{4,}", title)
        }

        matches = []

        for entry in feed.entries:
            trend = entry.get("title", "")

            overlap = terms & {
                word.lower()
                for word in re.findall(r"[A-Za-z0-9]{4,}", trend)
            }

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
            "note": (
                "This checks current trending searches only; "
                "it is not historical per-article search volume."
            ),
        }

    except Exception as exc:
        return {
            "status": "unavailable",
            "source": "Google Trends",
            "reason": str(exc)[:180],
        }


def _youtube_views(title: str):
    key = settings.YOUTUBE_API_KEY.strip()

    if not key:
        return {
            "status": "not_configured",
            "source": "YouTube",
            "reason": (
                "Add YOUTUBE_API_KEY to backend/.env "
                "to enable YouTube search metrics."
            ),
        }

    try:
        search = requests.get(
            "https://www.googleapis.com/youtube/v3/search",
            params={
                "part": "snippet",
                "q": title[:160],
                "type": "video",
                "maxResults": 10,
                "key": key,
            },
            timeout=10,
        )

        search.raise_for_status()

        ids = [
            item["id"]["videoId"]
            for item in search.json().get("items", [])
        ]

        if not ids:
            return {
                "status": "measured",
                "source": "YouTube",
                "video_count": 0,
                "views": 0,
                "videos": [],
            }

        stats = requests.get(
            "https://www.googleapis.com/youtube/v3/videos",
            params={
                "part": "statistics,snippet",
                "id": ",".join(ids),
                "key": key,
            },
            timeout=10,
        )

        stats.raise_for_status()

        videos = []

        for item in stats.json().get("items", []):
            snippet = item.get("snippet", {})
            metrics = item.get("statistics", {})

            videos.append({
                "title": snippet.get("title"),
                "channel": snippet.get("channelTitle"),
                "views": int(metrics.get("viewCount", 0)),
                "likes": (
                    int(metrics.get("likeCount", 0))
                    if "likeCount" in metrics
                    else None
                ),
                "url": (
                    f"https://www.youtube.com/watch?v={item['id']}"
                ),
            })

        return {
            "status": "measured",
            "source": "YouTube",
            "video_count": len(videos),
            "views": sum(video["views"] for video in videos),
            "videos": videos,
        }

    except Exception as exc:
        return {
            "status": "unavailable",
            "source": "YouTube",
            "reason": str(exc)[:180],
        }


# Individual article analytics endpoint.
# The /trending/articles endpoint is maintained by trending_routes.py.
@router.get("/analytics/{article_id}")
def get_article_analytics(
    article_id: int,
    refresh: bool = False,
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
            detail="Article not found",
        )

    cached = ANALYTICS_CACHE.get(article_id)

    if (
        not refresh
        and cached
        and time.time() - cached["saved_at"] < ANALYTICS_CACHE_TTL
    ):
        return cached["payload"]

    title = re.sub(r"\s+", " ", article.title).strip()

    payload = {
        "article_id": article.id,
        "title": article.title,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "cache_ttl_seconds": ANALYTICS_CACHE_TTL,
        "metrics": {
            "publisher_views": {
                "status": "not_publicly_available",
                "value": None,
                "note": (
                    "Publisher analytics are private; "
                    "no view count is inferred."
                ),
            },
            "gdelt": _gdelt_coverage(title),
            "reddit": _reddit_discussion(title),
            "youtube": _youtube_views(title),
            "google_trends": _google_trends_signal(title),
        },
        "methodology": (
            "GDELT or the clearly labelled Google News fallback "
            "measures matching coverage. Reddit metrics are direct "
            "when available; indexed Reddit links do not include "
            "engagement counts. YouTube measures views on matching "
            "videos. These are separate signals, not article page views."
        ),
    }

    ANALYTICS_CACHE[article_id] = {
        "saved_at": time.time(),
        "payload": payload,
    }

    return payload
