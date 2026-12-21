import feedparser
import requests

from datetime import datetime, timedelta, timezone
from dateutil import parser


RSS_FEEDS = {
    "The Hindu": (
        "https://www.thehindu.com/news/national/feeder/default.rss"
    ),
    "Indian Express": (
        "https://indianexpress.com/section/india/feed/"
    ),
    "NDTV": (
        "https://feeds.feedburner.com/ndtvnews-india-news"
    ),
    "News18 India": (
        "https://www.news18.com/commonfeeds/v1/eng/rss/india.xml"
    ),
    "Firstpost India": (
        "https://www.firstpost.com/commonfeeds/v1/mfp/rss/india.xml"
    ),
    "ABP Live India": (
        "https://news.abplive.com/news/india/feed"
    ),
    "Onmanorama India": (
        "https://www.onmanorama.com/news/india.feeds.onmrss.xml"
    ),
    "Scroll": (
        "https://feeds.feedburner.com/ScrollinArticles.rss"
    ),
}

WINDOW_HOURS = 24
REQUEST_TIMEOUT = 20


def parse_timestamp(value):
    """
    Parse an RSS timestamp and normalize it to aware UTC.

    Returns None when the timestamp is missing, invalid,
    or does not contain timezone information.
    """

    if not value:
        return None

    try:
        parsed = parser.parse(value)

        # Do not guess the timezone of an ambiguous timestamp.
        if parsed.tzinfo is None:
            return None

        return parsed.astimezone(timezone.utc)

    except (ValueError, TypeError, OverflowError):
        return None


def to_naive_utc(value):
    """
    Convert an aware UTC datetime to naive UTC.

    SQLite does not reliably preserve timezone information
    in SQLAlchemy DateTime columns. We therefore store UTC
    consistently as naive datetime values.
    """

    if value is None:
        return None

    return value.astimezone(timezone.utc).replace(tzinfo=None)


def collect_from_feed(source, feed_url, now):
    """
    Collect eligible articles from one RSS feed.

    An article qualifies when at least one valid publication
    or update timestamp falls within the rolling 24-hour window.

    Future timestamps are ignored.
    """

    articles = []

    try:
        response = requests.get(
            feed_url,
            timeout=REQUEST_TIMEOUT,
            headers={
                "User-Agent": "IndiaIn5Stories/0.1"
            }
        )

        response.raise_for_status()

        feed = feedparser.parse(response.content)

        cutoff = now - timedelta(hours=WINDOW_HOURS)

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

            # Ignore future timestamps.
            valid_timestamps = [
                timestamp
                for timestamp in (published_at, updated_at)
                if timestamp is not None and timestamp <= now
            ]

            if not valid_timestamps:
                continue

            # At least one valid timestamp must fall inside
            # the rolling 24-hour window.
            eligible_timestamps = [
                timestamp
                for timestamp in valid_timestamps
                if cutoff <= timestamp <= now
            ]

            if not eligible_timestamps:
                continue

            # Use the latest valid timestamp, not a future one.
            latest_update_at = max(valid_timestamps)

            articles.append({
                "title": title,
                "url": url,
                "source": source,
                "summary": entry.get("summary", ""),

                # Store timestamps consistently as naive UTC.
                "published_at": to_naive_utc(
                    published_at
                    if published_at is not None
                    and published_at <= now
                    else None
                ),

                "latest_update_at": to_naive_utc(
                    latest_update_at
                ),

                # RSS timestamps do not prove that an update
                # contains a meaningful new development.
                "meaningful_update": "unknown",
            })

    except requests.RequestException as error:
        print(f"Feed error ({source}): {error}")

    except Exception as error:
        print(f"Unexpected feed error ({source}): {error}")

    return articles


def collect_all_news():
    """
    Collect eligible news from all configured RSS feeds.
    """

    now = datetime.now(timezone.utc)

    all_articles = []

    print(
        f"Collection started at: "
        f"{now.strftime('%Y-%m-%d %H:%M:%S UTC')}"
    )

    print(
        f"Eligibility window: "
        f"{WINDOW_HOURS} rolling hours"
    )

    for source, feed_url in RSS_FEEDS.items():

        print(f"\nCollecting from {source}...")

        articles = collect_from_feed(
            source,
            feed_url,
            now
        )

        print(
            f"Eligible articles from {source}: "
            f"{len(articles)}"
        )

        all_articles.extend(articles)

    print(
        f"\nTotal eligible articles discovered: "
        f"{len(all_articles)}"
    )

    return all_articles