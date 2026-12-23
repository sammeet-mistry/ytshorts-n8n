
import hashlib
import json
import re

from datetime import datetime, timezone
from difflib import SequenceMatcher
from urllib.parse import urlparse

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
    value = re.sub(r"[^a-z0-9\s]", " ", value)
    value = re.sub(r"\s+", " ", value).strip()

    return value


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
# SIMILARITY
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

    return (
        sequence_score * 0.5
        + jaccard_score * 0.5
    )


def article_similarity(first, second):
    title_score = text_similarity(
        first.title,
        second.title
    )

    first_summary = (
        first.summary or first.event_description or ""
    )

    second_summary = (
        second.summary or second.event_description or ""
    )

    summary_score = text_similarity(
        first_summary,
        second_summary
    )

    if first_summary and second_summary:
        return (
            title_score * 0.75
            + summary_score * 0.25
        )

    return title_score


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

    # Missing dates do not automatically exclude a match.
    if not first_date or not second_date:
        return True

    difference = abs(
        (first_date - second_date).days
    )

    return difference <= 1


# ==================================================
# LOCATION COMPATIBILITY
# ==================================================

def locations_compatible(first, second):
    first_state = normalize_text(first.state)
    second_state = normalize_text(second.state)

    first_city = normalize_text(first.city)
    second_city = normalize_text(second.city)

    if first_state and second_state:
        if first_state != second_state:
            return False

    if first_city and second_city:
        if first_city != second_city:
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

    return hashlib.sha256(
        base_text.encode("utf-8")
    ).hexdigest()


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



def publisher_domain(article):
    """Return a normalized publisher hostname for corroboration grouping."""
    if not article.url:
        return None

    try:
        hostname = urlparse(article.url).hostname
    except (TypeError, ValueError):
        return None

    if not hostname:
        return None

    hostname = hostname.lower().strip(".")
    if hostname.startswith("www."):
        hostname = hostname[4:]

    return hostname or None


# ==================================================
# EVENT GROUPING
# ==================================================

def can_join_group(article, group_articles):
    """
    An article must match every article already in a group.
    This prevents weak transitive duplicate matches.
    """

    scores = []

    for existing_article in group_articles:
        matched, similarity = same_event(
            article,
            existing_article
        )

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
            can_join, group_score = can_join_group(
                article,
                group
            )

            if can_join:
                matching_groups.append(
                    (group_index, group_score)
                )

        if not matching_groups:
            groups.append([article])
            continue

        matching_groups.sort(
            key=lambda item: item[1],
            reverse=True
        )

        selected_group_index = matching_groups[0][0]

        groups[selected_group_index].append(article)

    return groups


# ==================================================
# CREDIBILITY CHECK
# ==================================================

def check_basic_credibility(article):
    """
    Uses the existing scoring system's source reliability score.
    Does not require event dates or multiple reporting sources.
    """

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
        .filter(
            NewsArticle.extraction_status == "completed"
        )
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

    now = datetime.now(timezone.utc).replace(
        tzinfo=None
    )

    for group in grouped_articles:
        event_groups += 1

        # Keep the highest-priority article as the
        # representative of the event.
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

        unique_publisher_domains = sorted({
            domain
            for article in group
            if (domain := publisher_domain(article))
        })

        source_count = len(unique_publisher_domains)

        credibility_passed, credibility_reason = (
            check_basic_credibility(canonical)
        )

        # Distinct hostnames are a stronger signal than publisher display names,
        # but syndicated reporting can still share the same underlying source.
        # Keep the limitation explicit in the verification notes.
        corroboration_signal = source_count >= 2

        if credibility_passed and corroboration_signal:
            usable_count += 1
<<<<<<< HEAD
            canonical_status = "auto_verified"
            canonical_notes = (
                f"{credibility_reason} "
                f"Found {source_count} distinct publisher domains. "
                "This is an automated corroboration signal, not proof of "
                "independent reporting; syndicated coverage may share one source."
            )
=======
            # Basic automated credibility checks passed; this is not proof of multi-source corroboration.
            canonical_status = "auto_verified"
>>>>>>> bd792dd8f12ab5745fafeea3c5d13a55069f0449
        else:
            low_credibility_count += 1
            canonical_status = "needs_more_evidence"

            if not credibility_passed:
                canonical_notes = credibility_reason
            else:
                canonical_notes = (
                    "Source credibility check passed, but fewer than two "
                    "distinct publisher domains were found. "
                    f"Distinct publisher domains: {source_count}. "
                    "Treat this story as single-domain until more coverage is found."
                )

        for article in group:
            article.event_fingerprint = fingerprint

            article.duplicate_of_id = (
                None
                if article.id == canonical.id
                else canonical.id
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
                article.verification_notes = canonical_notes
            else:
                article.event_match_score = article_similarity(
                    article,
                    canonical
                )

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
