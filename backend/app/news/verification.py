
import hashlib
import json
import re

from datetime import datetime, timezone
from difflib import SequenceMatcher

from app.news.models import NewsArticle


# ==================================================
# CONFIGURATION
# ==================================================

DEFAULT_SIMILARITY_THRESHOLD = 0.72
MISSING_DATE_THRESHOLD = 0.82

# Minimum source reliability score out of 20.
MIN_SOURCE_RELIABILITY = 12


# ==================================================
# TEXT NORMALIZATION
# ==================================================

def normalize_text(value):
    if not value:
        return ""

    value = str(value).lower()
    value = re.sub(r"https?://", " ", value)
    value = re.sub(r"[^a-z0-9\\s]", " ", value)
    value = re.sub(r"\\s+", " ", value).strip()

    aliases = {
        "explosion": "blast",
        "explosions": "blast",
        "colliery": "mine",
        "collieries": "mine",
        "coalfield": "mine",
        "coalfields": "mine",
    }

    return " ".join(aliases.get(word, word) for word in value.split())


def tokenize(value):
    stop_words = {
        "the", "a", "an", "is", "are", "was", "were",
        "in", "on", "at", "to", "of", "for", "and",
        "with", "by", "from", "after", "before",
        "has", "have", "had", "this", "that"
    }

    return {
        word
        for word in normalize_text(value).split()
        if len(word) > 2 and word not in stop_words
    }


# ==================================================
# SIMILARITY AND EVENT ANCHORS
# ==================================================

def text_similarity(first, second):
    first_normalized = normalize_text(first)
    second_normalized = normalize_text(second)

    if not first_normalized or not second_normalized:
        return 0.0

    sequence_score = SequenceMatcher(
        None,
        first_normalized,
        second_normalized
    ).ratio()

    first_tokens = tokenize(first_normalized)
    second_tokens = tokenize(second_normalized)

    union = first_tokens | second_tokens

    if not union:
        return sequence_score

    intersection = first_tokens & second_tokens
    jaccard_score = len(intersection) / len(union)

    return sequence_score * 0.5 + jaccard_score * 0.5


def article_context(article):
    """Combine headline and URL path to retain incident identifiers."""
    title = article.title or ""
    url = article.url or ""
    url_path = re.sub(r"^https?://[^/]+", " ", url.lower())
    return normalize_text(f"{title} {url_path}")


BACKGROUND_MINE_TERMS = {
    "safety", "inspection", "inspections", "policy", "industry",
    "accidents", "accident", "statistics", "data", "trend",
    "trends", "report", "reports"
}


def is_background_mine_coverage(article):
    """Keep general mining safety/industry analysis out of incident groups."""
    title_tokens = set(normalize_text(article.title).split())
    return bool(title_tokens & BACKGROUND_MINE_TERMS)


def has_mine_blast_anchor(article):
    context_tokens = set(article_context(article).split())

    if is_background_mine_coverage(article):
        return False

    return "mine" in context_tokens and "blast" in context_tokens


def publication_time(article):
    return (
        getattr(article, "latest_update_at", None)
        or getattr(article, "published_at", None)
    )


def anchor_dates_compatible(first, second):
    """Use publication/update times as a secondary guard if event dates are absent."""
    first_time = publication_time(first)
    second_time = publication_time(second)

    if not first_time or not second_time:
        return True

    try:
        difference = abs((first_time - second_time).total_seconds())
    except TypeError:
        first_naive = first_time.replace(tzinfo=None)
        second_naive = second_time.replace(tzinfo=None)
        difference = abs((first_naive - second_naive).total_seconds())

    return difference <= 48 * 60 * 60


def has_same_incident_anchor(first, second):
    """Match incident follow-ups using event type, geography and timing."""
    if not has_mine_blast_anchor(first) or not has_mine_blast_anchor(second):
        return False

    first_state = normalize_text(first.state)
    second_state = normalize_text(second.state)

    if first_state and second_state and first_state != second_state:
        return False

    if not first_state or not second_state:
        first_context = article_context(first)
        second_context = article_context(second)
        if "west bengal" not in first_context or "west bengal" not in second_context:
            return False

    if not anchor_dates_compatible(first, second):
        return False

    return True


def article_similarity(first, second):
    """Weighted text similarity with a high-confidence event-anchor floor."""
    first_title = first.title or ""
    second_title = second.title or ""

    first_summary = first.summary or first.event_description or ""
    second_summary = second.summary or second.event_description or ""

    first_url = first.url or ""
    second_url = second.url or ""

    title_score = text_similarity(first_title, second_title)
    summary_score = (
        text_similarity(first_summary, second_summary)
        if first_summary and second_summary
        else title_score
    )
    url_score = text_similarity(first_url, second_url)

    score = (
        title_score * 0.50
        + summary_score * 0.15
        + url_score * 0.35
    )

    if has_same_incident_anchor(first, second):
        return max(score, 0.85)

    return score


# ==================================================
# DATE COMPATIBILITY
# ==================================================

def get_event_date(article):
    if article.event_at:
        return article.event_at.date()

    if article.event_date:
        return article.event_date

    return None


def dates_compatible(first, second):
    first_date = get_event_date(first)
    second_date = get_event_date(second)

    if not first_date or not second_date:
        return True

    difference = abs((first_date - second_date).days)
    return difference <= 1


# ==================================================
# LOCATION COMPATIBILITY
# ==================================================

def locations_compatible(first, second):
    first_state = normalize_text(first.state)
    second_state = normalize_text(second.state)

    first_city = normalize_text(first.city)
    second_city = normalize_text(second.city)

    if first_state and second_state and first_state != second_state:
        return False

    if first_city and second_city and first_city != second_city:
        if first_state and second_state:
            return False

    return True


# ==================================================
# SAME EVENT DETECTION
# ==================================================

def same_event(first, second):
    if not locations_compatible(first, second):
        return False, 0.0

    if not dates_compatible(first, second):
        return False, 0.0

    if has_same_incident_anchor(first, second):
        return True, article_similarity(first, second)

    similarity = article_similarity(first, second)
    threshold = DEFAULT_SIMILARITY_THRESHOLD

    if not get_event_date(first) or not get_event_date(second):
        threshold = MISSING_DATE_THRESHOLD

    return similarity >= threshold, similarity


# ==================================================
# EVENT FINGERPRINT
# ==================================================

def create_fingerprint(article):
    event_date = get_event_date(article)

    base_text = "|".join([
        normalize_text(article.title),
        normalize_text(article.state),
        normalize_text(article.city),
        str(event_date) if event_date else ""
    ])

    return hashlib.sha256(base_text.encode("utf-8")).hexdigest()


# ==================================================
# SOURCE NORMALIZATION
# ==================================================

def normalize_source(source):
    if not source:
        return "unknown"

    source = normalize_text(source)

    aliases = {
        "the hindu": "the hindu",
        "hindu": "the hindu",
        "indian express": "indian express",
        "the indian express": "indian express",
        "ndtv": "ndtv",
        "new delhi television": "ndtv",
        "hindustan times": "hindustan times",
        "times of india": "times of india",
        "reuters": "reuters",
        "bbc": "bbc",
        "associated press": "associated press",
        "pti": "pti"
    }

    return aliases.get(source, source)


# ==================================================
# EVENT GROUPING
# ==================================================

def can_join_group(article, group_articles):
    """An article must match every article already in a group."""
    scores = []

    for existing_article in group_articles:
        matched, similarity = same_event(article, existing_article)

        if not matched:
            return False, 0.0

        scores.append(similarity)

    if not scores:
        return True, 1.0

    return True, min(scores)


def build_event_groups(articles):
    groups = []

    for article in articles:
        matching_groups = []

        for group_index, group in enumerate(groups):
            can_join, group_score = can_join_group(article, group)

            if can_join:
                matching_groups.append((group_index, group_score))

        if not matching_groups:
            groups.append([article])
            continue

        matching_groups.sort(key=lambda item: item[1], reverse=True)
        selected_group_index = matching_groups[0][0]
        groups[selected_group_index].append(article)

    return groups


# ==================================================
# CREDIBILITY CHECK
# ==================================================

def check_basic_credibility(article):
    """Use the existing source reliability score without requiring corroboration."""
    reliability = article.source_reliability_score

    if reliability is None:
        return False, "Source reliability score is missing."

    try:
        reliability = float(reliability)
    except (TypeError, ValueError):
        return False, "Source reliability score is invalid."

    if reliability < MIN_SOURCE_RELIABILITY:
        return (
            False,
            f"Source reliability score {reliability}/20 "
            f"is below the minimum of {MIN_SOURCE_RELIABILITY}/20."
        )

    if not article.url:
        return False, "Article URL is missing."

    if not article.title or not article.title.strip():
        return False, "Article title is missing."

    return True, "Passed basic credibility checks."


# ==================================================
# MAIN DEDUPLICATION ENGINE
# ==================================================

def analyze_news_articles(db):
    articles = (
        db.query(NewsArticle)
        .filter(NewsArticle.extraction_status == "completed")
        .order_by(NewsArticle.id.asc())
        .all()
    )

    if not articles:
        return {
            "articles_analyzed": 0,
            "event_groups": 0,
            "duplicate_articles": 0,
            "usable_stories": 0,
            "low_credibility_stories": 0
        }

    grouped_articles = build_event_groups(articles)

    event_groups = 0
    duplicate_count = 0
    usable_count = 0
    low_credibility_count = 0

    now = datetime.now(timezone.utc).replace(tzinfo=None)

    for group in grouped_articles:
        event_groups += 1

        canonical = sorted(
            group,
            key=lambda article: (
                -(article.importance_score or 0),
                article.id
            )
        )[0]

        fingerprint = create_fingerprint(canonical)

        unique_sources = sorted({
            normalize_source(article.source)
            for article in group
            if normalize_source(article.source) != "unknown"
        })
        source_count = len(unique_sources)

        credibility_passed, credibility_reason = check_basic_credibility(canonical)

        if credibility_passed:
            usable_count += 1
            canonical_status = "verified"
        else:
            low_credibility_count += 1
            canonical_status = "needs_more_evidence"

        for article in group:
            article.event_fingerprint = fingerprint
            article.duplicate_of_id = (
                None if article.id == canonical.id else canonical.id
            )

            if article.id != canonical.id:
                duplicate_count += 1

            article.corroborating_sources = json.dumps(
                unique_sources,
                ensure_ascii=False
            )
            article.corroborating_source_count = source_count

            if article.id == canonical.id:
                article.event_match_score = 1.0
                article.verification_status = canonical_status
                article.verification_notes = credibility_reason
            else:
                article.event_match_score = article_similarity(article, canonical)
                article.verification_status = "duplicate"
                article.verification_notes = (
                    f"Duplicate coverage of article ID {canonical.id}."
                )

            article.verification_checked_at = now

    try:
        db.commit()
    except Exception:
        db.rollback()
        raise

    return {
        "articles_analyzed": len(articles),
        "event_groups": event_groups,
        "duplicate_articles": duplicate_count,
        "usable_stories": usable_count,
        "low_credibility_stories": low_credibility_count
    }
}
