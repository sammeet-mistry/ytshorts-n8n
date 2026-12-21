import feedparser
import requests

from datetime import datetime, timedelta, timezone
from dateutil import parser
from urllib.parse import quote_plus


# Google News search feeds target very recent coverage. The existing
# publisher feeds remain as a 24-hour fallback so quiet news cycles
# do not leave the collector with an empty pool.
GOOGLE_NEWS_QUERIES = {
    "Google News - India (last 2h)": "India when:2h",
    "Google News - Indian politics (last 2h)": "India politics when:2h",
    "Google News - India business (last 2h)": "India business when:2h",
    "Google News - India technology (last 2h)": "India technology when:2h",
    "Google News - India environment (last 2h)": "India environment when:2h",
    "Google News - India infrastructure (last 2h)": "India infrastructure when:2h",
    "Google News - India public safety (last 2h)": "India accident OR crime OR safety when:2h",
}

PUBLISHER_RSS_FEEDS = {
    "The Hindu": "https://www.thehindu.com/news/national/feeder/default.rss",
    "Indian Express": "https://indianexpress.com/section/india/feed/",
    "NDTV": "https://feeds.feedburner.com/ndtvnews-india-news",
}

PRIORITY_HOURS = 2
WINDOW_HOURS = 24
REQUEST_TIMEOUT = 15
USER_AGENT = "Mozilla/5.0 (compatible; IndiaIn5Stories/1.0; +https://news.google.com)"


def build_google_news_url(query):
    encoded_query = quote_plus(query)
    return (
        "https://news.google.com/rss/search?"
        f"q={encoded_query}&hl=en-IN&gl=IN&ceid=IN%3Aen"
    )


def parse_timestamp(value):
    """Parse an RSS timestamp and normalize it to aware UTC."""
    if not value:
        return None

    try:
        parsed = parser.parse(value)
        if parsed.tzinfo is None:
            return None
        return parsed.astimezone(timezone.utc)
    except (ValueError, TypeError, OverflowError):
        return None


def to_naive_utc(value):
    """Convert an aware datetime to naive UTC for SQLite storage."""
    if value is None:
        return None
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def collect_from_feed(source, feed_url, now):
    """
    Collect articles published in the last 24 hours.

    The publication time determines freshness priority. An old article
    that was merely updated recently is not automatically classified
    as breaking news; its update timestamp is retained separately.
    """
    articles = []
    cutoff = now - timedelta(hours=WINDOW_HOURS)
    priority_cutoff = now - timedelta(hours=PRIORITY_HOURS)

    try:
        response = requests.get(
            feed_url,
            timeout=REQUEST_TIMEOUT,
            headers={"User-Agent": USER_AGENT},
        )
        response.raise_for_status()
        feed = feedparser.parse(response.content)

        if getattr(feed, "bozo", False):
            print(f"Feed parsing warning ({source}): {feed.bozo_exception}")

        for entry in feed.entries:
            title = (entry.get("title") or "").strip()
            url = (entry.get("link") or "").strip()
            if not title or not url:
                continue

            published_at = parse_timestamp(entry.get("published"))
            updated_at = parse_timestamp(entry.get("updated"))

            valid_timestamps = [
                timestamp
                for timestamp in (published_at, updated_at)
                if timestamp is not None and timestamp <= now
            ]
            if not valid_timestamps:
                continue

            # Prefer original publication time for freshness. Only use
            # updated_at when the publisher provides no published time.
            freshness_at = (
                published_at
                if published_at is not None and published_at <= now
                else updated_at
            )
            if freshness_at is None or freshness_at < cutoff:
                continue

            latest_update_at = max(valid_timestamps)
            freshness_bucket = (
                "0-2h" if freshness_at >= priority_cutoff else "2-24h"
            )

            articles.append({
                "title": title,
                "url": url,
                "source": source,
                "summary": entry.get("summary", ""),
                "published_at": to_naive_utc(
                    published_at
                    if published_at is not None and published_at <= now
                    else None
                ),
                "latest_update_at": to_naive_utc(latest_update_at),
                "meaningful_update": "unknown",
                # Informational collector fields; the database route
                # intentionally persists only its existing model fields.
                "freshness_at": to_naive_utc(freshness_at),
                "freshness_bucket": freshness_bucket,
            })

    except requests.RequestException as error:
        print(f"Feed error ({source}): {error}")
    except Exception as error:
        print(f"Unexpected feed error ({source}): {error}")

    return articles


def collect_all_news():
    """
    Collect 0-2h Google News results first, then 24h publisher fallback.

    Results are deduplicated by URL and title, retaining the freshest
    timestamp/source record. Fresh articles are returned before older
    fallback articles so downstream processing can prioritize them.
    """
    now = datetime.now(timezone.utc)
    all_articles = []

    print(
        f"Collection started at: {now.strftime('%Y-%m-%d %H:%M:%S UTC')}"
    )
    print(
        f"Priority window: {PRIORITY_HOURS} hours | "
        f"Fallback window: {WINDOW_HOURS} hours"
    )

    feeds = [
        (source, build_google_news_url(query))
        for source, query in GOOGLE_NEWS_QUERIES.items()
    ]
    feeds.extend(PUBLISHER_RSS_FEEDS.items())

    for source, feed_url in feeds:
        print(f"\nCollecting from {source}...")
        articles = collect_from_feed(source, feed_url, now)
        fresh_count = sum(
            article["freshness_bucket"] == "0-2h"
            for article in articles
        )
        print(
            f"Eligible: {len(articles)} | "
            f"published within 2h: {fresh_count}"
        )
        all_articles.extend(articles)

    # Google News and publisher RSS feeds frequently contain the same
    # story with different tracking URLs. Deduplicate on normalized URL,
    # then title as a fallback, keeping the newest publication record.
    deduplicated = {}
    for article in all_articles:
        normalized_url = article["url"].split("?")[0].rstrip("/").lower()
        normalized_title = " ".join(article["title"].lower().split())
        key = normalized_url or normalized_title
        existing = deduplicated.get(key)

        incoming_time = article.get("freshness_at") or datetime.min
        existing_time = (
            existing.get("freshness_at") if existing else datetime.min
        )
        if existing is None or incoming_time > existing_time:
            deduplicated[key] = article

    results = list(deduplicated.values())
    results.sort(
        key=lambda article: article.get("freshness_at") or datetime.min,
        reverse=True,
    )

    fresh_count = sum(
        article["freshness_bucket"] == "0-2h"
        for article in results
    )
    fallback_count = len(results) - fresh_count

    print("\nCollection summary:")
    print(f"Unique articles: {len(results)}")
    print(f"Published within 0-2 hours: {fresh_count}")
    print(f"Published within 2-24 hours (fallback): {fallback_count}")

    return results
