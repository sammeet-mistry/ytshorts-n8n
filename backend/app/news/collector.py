import ipaddress
import socket
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlparse

import feedparser
import requests
from bs4 import BeautifulSoup
from dateutil import parser


RSS_FEEDS = {
    "The Hindu": "https://www.thehindu.com/news/national/feeder/default.rss",
    "Indian Express": "https://indianexpress.com/section/india/feed/",
    "NDTV": "https://feeds.feedburner.com/ndtvnews-india-news",
    "News18 India": "https://www.news18.com/commonfeeds/v1/eng/rss/india.xml",
    "Firstpost India": "https://www.firstpost.com/commonfeeds/v1/mfp/rss/india.xml",
    "ABP Live India": "https://news.abplive.com/news/india/feed",
    "Onmanorama India": "https://www.onmanorama.com/news/india.feeds.onmrss.xml",
    "Scroll": "https://feeds.feedburner.com/ScrollinArticles.rss",
}

WINDOW_HOURS = 24
REQUEST_TIMEOUT = 20
ARTICLE_TIMEOUT = 8
ARTICLE_MAX_BYTES = 1_000_000
ARTICLE_MAX_CHARS = 6_000
ARTICLE_WORKERS = 8
USER_AGENT = "PublicNewsBrief/1.0 (news article text extraction)"


def parse_timestamp(value):
    if not value:
        return None
    try:
        parsed = parser.parse(value)
        return parsed.astimezone(timezone.utc) if parsed.tzinfo else None
    except (ValueError, TypeError, OverflowError):
        return None


def to_naive_utc(value):
    return value.astimezone(timezone.utc).replace(tzinfo=None) if value else None


def _is_public_http_url(url):
    """Reject non-HTTP URLs and hosts resolving to local/private addresses."""
    try:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            return False
        if parsed.username or parsed.password:
            return False

        hostname = parsed.hostname.lower()
        if hostname == "localhost" or hostname.endswith(".localhost") or hostname.endswith(".local"):
            return False

        addresses = socket.getaddrinfo(hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
        if not addresses:
            return False

        for address in addresses:
            ip = ipaddress.ip_address(address[4][0])
            if not ip.is_global:
                return False
        return True
    except (ValueError, OSError):
        return False


def extract_article_text(url):
    """
    Fetch a public article page and extract its readable text.
    Redirects are checked individually; response size and time are bounded.
    """
    current_url = url

    for _ in range(4):
        if not _is_public_http_url(current_url):
            return "", "blocked_or_invalid_url"

        try:
            response = requests.get(
                current_url,
                timeout=ARTICLE_TIMEOUT,
                headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"},
                stream=True,
                allow_redirects=False,
            )
        except requests.RequestException:
            return "", "fetch_failed"

        if response.status_code in {301, 302, 303, 307, 308}:
            location = response.headers.get("Location")
            response.close()
            if not location:
                return "", "redirect_without_location"
            current_url = urljoin(current_url, location)
            continue

        try:
            response.raise_for_status()
            content_type = response.headers.get("Content-Type", "").lower()
            if "html" not in content_type and "xhtml" not in content_type:
                return "", "not_html"

            content_length = response.headers.get("Content-Length")
            if content_length and int(content_length) > ARTICLE_MAX_BYTES:
                return "", "page_too_large"

            chunks = []
            total = 0
            for chunk in response.iter_content(chunk_size=16_384):
                if not chunk:
                    continue
                total += len(chunk)
                if total > ARTICLE_MAX_BYTES:
                    return "", "page_too_large"
                chunks.append(chunk)

            html = b"".join(chunks)
        except (requests.RequestException, ValueError):
            return "", "fetch_failed"
        finally:
            response.close()

        soup = BeautifulSoup(html, "lxml")

        for node in soup.select(
            "script, style, noscript, svg, nav, header, footer, "
            "aside, form, iframe, button, [aria-hidden='true']"
        ):
            node.decompose()

        article_node = soup.find("article")
        if article_node is None:
            article_node = soup.find("main")
        if article_node is None:
            article_node = soup.body or soup

        text = " ".join(article_node.stripped_strings)
        text = " ".join(text.split())

        if len(text) < 250:
            return "", "insufficient_article_text"

        return text[:ARTICLE_MAX_CHARS], "fetched"

    return "", "too_many_redirects"


def _enrich_article(item):
    text, status = extract_article_text(item.get("url", ""))
    item["article_text"] = text
    item["article_text_status"] = status
    return item


def parse_feed_entries(source, feed_url, now, window_hours=WINDOW_HOURS):
    articles = []
    try:
        response = requests.get(
            feed_url,
            timeout=REQUEST_TIMEOUT,
            headers={"User-Agent": USER_AGENT},
        )
        response.raise_for_status()
        feed = feedparser.parse(response.content)
        cutoff = now - timedelta(hours=window_hours)

        for entry in feed.entries:
            title = (entry.get("title") or "").strip()
            url = (entry.get("link") or "").strip()
            if not title or not url:
                continue

            published = parse_timestamp(entry.get("published"))
            updated = parse_timestamp(entry.get("updated"))
            valid = [value for value in (published, updated) if value and value <= now]

            if not valid or not any(cutoff <= value <= now for value in valid):
                continue

            articles.append(
                {
                    "title": title,
                    "url": url,
                    "source": source,
                    "summary": entry.get("summary", ""),
                    "published_at": to_naive_utc(
                        published if published and published <= now else None
                    ),
                    "latest_update_at": to_naive_utc(max(valid)),
                    "meaningful_update": "unknown",
                }
            )
    except requests.RequestException as error:
        print(f"Feed error ({source}): {error}")
    except Exception as error:
        print(f"Unexpected feed error ({source}): {error}")

    return articles


def collect_from_feed(source, feed_url, now, window_hours=WINDOW_HOURS):
    return parse_feed_entries(source, feed_url, now, window_hours)


def collect_news(selected_sources=None, window_hours=WINDOW_HOURS):
    sources = list(RSS_FEEDS) if selected_sources is None else list(selected_sources)
    unknown = [source for source in sources if source not in RSS_FEEDS]
    if unknown:
        raise ValueError(f"Unsupported publisher(s): {', '.join(unknown)}")

    now = datetime.now(timezone.utc)
    articles = []

    for source in sources:
        print(f"Collecting from {source}...")
        found = collect_from_feed(source, RSS_FEEDS[source], now, window_hours)
        print(f"Eligible articles from {source}: {len(found)}")
        articles.extend(found)

    # Fetch article pages concurrently so a large collection does not become
    # a long sequence of slow, one-by-one HTTP requests.
    if articles:
        print(f"Reading full article pages for {len(articles)} collected stories...")
        with ThreadPoolExecutor(max_workers=ARTICLE_WORKERS) as executor:
            futures = [executor.submit(_enrich_article, item) for item in articles]
            for future in as_completed(futures):
                try:
                    future.result()
                except Exception as error:
                    print(f"Article text extraction error: {error}")

    fetched = sum(1 for item in articles if item.get("article_text_status") == "fetched")
    print(f"Article text extracted: {fetched}/{len(articles)}")
    return articles


def collect_all_news():
    return collect_news(window_hours=WINDOW_HOURS)
