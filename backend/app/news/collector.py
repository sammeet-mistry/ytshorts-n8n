import feedparser
import requests
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from dateutil import parser

RSS_FEEDS = {
 "The Hindu":"https://www.thehindu.com/news/national/feeder/default.rss",
 "Indian Express":"https://indianexpress.com/section/india/feed/",
 "NDTV":"https://feeds.feedburner.com/ndtvnews-india-news",
 "News18 India":"https://www.news18.com/commonfeeds/v1/eng/rss/india.xml",
 "Firstpost India":"https://www.firstpost.com/commonfeeds/v1/mfp/rss/india.xml",
 "ABP Live India":"https://news.abplive.com/news/india/feed",
 "Onmanorama India":"https://www.onmanorama.com/news/india.feeds.onmrss.xml",
 "Scroll":"https://feeds.feedburner.com/ScrollinArticles.rss",
}
WINDOW_HOURS=24
REQUEST_TIMEOUT=10
MAX_FEED_WORKERS=8

def parse_timestamp(value):
    if not value: return None
    try:
        parsed=parser.parse(value)
        return parsed.astimezone(timezone.utc) if parsed.tzinfo else None
    except (ValueError,TypeError,OverflowError): return None

def to_naive_utc(value):
    return value.astimezone(timezone.utc).replace(tzinfo=None) if value else None

def collect_from_feed(source,feed_url,now,window_hours=WINDOW_HOURS):
    articles=[]
    try:
        response=requests.get(feed_url,timeout=REQUEST_TIMEOUT,headers={"User-Agent":"IndiaIn5Stories/0.1"})
        response.raise_for_status()
        feed=feedparser.parse(response.content)
        cutoff=now-timedelta(hours=window_hours)
        for entry in feed.entries:
            title=(entry.get("title") or "").strip(); url=(entry.get("link") or "").strip()
            if not title or not url: continue
            published=parse_timestamp(entry.get("published")); updated=parse_timestamp(entry.get("updated"))
            valid=[x for x in (published,updated) if x and x<=now]
            if not valid or not any(cutoff<=x<=now for x in valid): continue
            articles.append({"title":title,"url":url,"source":source,"summary":entry.get("summary",""),
                "published_at":to_naive_utc(published if published and published<=now else None),
                "latest_update_at":to_naive_utc(max(valid)),"meaningful_update":"unknown"})
    except requests.RequestException as error: print(f"Feed error ({source}): {error}")
    except Exception as error: print(f"Unexpected feed error ({source}): {error}")
    return articles

def collect_news(selected_sources=None,window_hours=WINDOW_HOURS):
    sources=list(RSS_FEEDS) if selected_sources is None else list(selected_sources)
    unknown=[source for source in sources if source not in RSS_FEEDS]
    if unknown: raise ValueError(f"Unsupported publisher(s): {', '.join(unknown)}")

    if not sources:
        return []

    now=datetime.now(timezone.utc)
    result=[]
    seen_urls=set()
    workers=min(MAX_FEED_WORKERS,len(sources))
    print(f"Starting parallel news collection from {len(sources)} publisher(s) with {workers} worker(s)...")

    # Each publisher is fetched independently. A slow feed no longer blocks
    # the other publishers; each request still has its own finite timeout.
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures={
            executor.submit(
                collect_from_feed,
                source,
                RSS_FEEDS[source],
                now,
                window_hours,
            ): source
            for source in sources
        }

        completed=0
        for future in as_completed(futures):
            source=futures[future]
            try:
                found=future.result()
            except Exception as error:
                # Keep collection resilient if an unexpected worker error occurs.
                print(f"Unexpected collection worker error ({source}): {error}")
                found=[]

            completed+=1
            new_count=0
            for article in found:
                url=article.get("url")
                if not url or url in seen_urls:
                    continue
                seen_urls.add(url)
                result.append(article)
                new_count+=1

            print(
                f"Collection progress: {completed}/{len(sources)} publishers complete; "
                f"{source}: {new_count} unique eligible article(s)."
            )

    print(f"Collection complete: {len(result)} unique eligible article(s) from {len(sources)} publisher(s).")
    return result

def collect_all_news():
    return collect_news(window_hours=WINDOW_HOURS)
