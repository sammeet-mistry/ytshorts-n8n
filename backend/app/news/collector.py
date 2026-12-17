
import feedparser
import requests

from datetime import datetime, timedelta, timezone
from dateutil import parser


RSS_FEEDS = {
    "The Hindu": "https://www.thehindu.com/news/national/feeder/default.rss",
    "Indian Express": "https://indianexpress.com/section/india/feed/",
    "NDTV": "https://feeds.feedburner.com/ndtvnews-india-news"
}

WINDOW_HOURS = 24


def parse_timestamp(value):
    """Convert a feed timestamp to an aware UTC datetime."""

    if not value:
        return None

    try:
        parsed = parser.parse(value)

        if parsed.tzinfo is None:
            return None

        return parsed.astimezone(timezone.utc)

    except (ValueError, TypeError, OverflowError):
        return None


def collect_from_feed(source, feed_url, now):
    articles = []

    try:
        response = requests.get(
            feed_url,
            timeout=20,
            headers={
                "User-Agent": "IndiaIn5Stories/0.1"
            }
        )
        response.raise_for_status()

        feed = feedparser.parse(response.content)

        for entry in feed.entries:
            title = entry.get("title", "").strip()
            url = entry.get("link", "").strip()

            if not title or not url:
                continue

            published_at = parse_timestamp(
                entry.get("published")
            )

            updated_at = parse_timestamp(
                entry.get("updated")
            )

            # A missing publication date is not enough
            # to establish 24-hour eligibility.
            if not published_at and not updated_at:
                continue

            # Only a publication or update inside the
            # rolling window makes the feed entry eligible.
            timestamps_in_window = [
                timestamp
                for timestamp in (published_at, updated_at)
                if timestamp is not None
                and now - timedelta(hours=WINDOW_HOURS)
                <= timestamp <= now
            ]

            if not timestamps_in_window:
                continue

            latest_update_at = updated_at or published_at

            articles.append({
                "title": title,
                "url": url,
                "source": source,
                "summary": entry.get("summary", ""),
                "published_at": published_at,
                "latest_update_at": latest_update_at
            })

    except requests.RequestException as error:
        print(f"Feed error ({source}): {error}")

    return articles


def collect_all_news():
    now = datetime.now(timezone.utc)
    all_articles = []

    for source, feed_url in RSS_FEEDS.items():
        print(f"Collecting from {source}...")

        articles = collect_from_feed(
            source,
            feed_url,
            now
        )

        print(f"Eligible articles: {len(articles)}")
        all_articles.extend(articles)

    return all_articles
