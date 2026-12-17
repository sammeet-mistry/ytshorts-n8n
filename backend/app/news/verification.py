
import hashlib
import json
import re

from collections import defaultdict
from datetime import datetime, timezone
from difflib import SequenceMatcher

from app.news.models import NewsArticle


# --------------------------------------------------
# MATCHING CONFIGURATION
# --------------------------------------------------

DEFAULT_SIMILARITY_THRESHOLD = 0.72

# When event dates are missing, require stronger text similarity.
MISSING_DATE_THRESHOLD = 0.82

# Compare every article with every member of a group.
# This prevents weak transitive matches.


# --------------------------------------------------
# TEXT NORMALIZATION
# --------------------------------------------------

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


# --------------------------------------------------
# TEXT SIMILARITY
# --------------------------------------------------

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


# --------------------------------------------------
# DATE COMPATIBILITY
# --------------------------------------------------

def dates_compatible(first, second):

    first_date = first.event_at
    second_date = second.event_at

    # Missing dates are not automatically contradictory,
    # but they require stronger text similarity later.
    if not first_date or not second_date:
        return True

    difference = abs(
        (first_date.date() - second_date.date()).days
    )

    return difference <= 1


# --------------------------------------------------
# LOCATION COMPATIBILITY
# --------------------------------------------------

def locations_compatible(first, second):

    first_state = normalize_text(first.state)
    second_state = normalize_text(second.state)

    first_city = normalize_text(first.city)
    second_city = normalize_text(second.city)

    # Different known states cannot describe the same
    # geographically local event.
    if first_state and second_state:
        if first_state != second_state:
            return False

    # Different known cities are treated as a conflict
    # when both articles identify the same state.
    if first_city and second_city:
        if first_city != second_city:
            if first_state and second_state:
                return False

    return True


# --------------------------------------------------
# SAME EVENT DECISION
# --------------------------------------------------

def same_event(first, second):

    if not locations_compatible(first, second):
        return False, 0.0

    if not dates_compatible(first, second):
        return False, 0.0

    similarity = article_similarity(first, second)

    threshold = DEFAULT_SIMILARITY_THRESHOLD

    if not first.event_at or not second.event_at:
        threshold = MISSING_DATE_THRESHOLD

    return similarity >= threshold, similarity


# --------------------------------------------------
# EVENT FINGERPRINT
# --------------------------------------------------

def create_fingerprint(article):

    base_text = "|".join([
        normalize_text(article.title),
        normalize_text(article.state),
        normalize_text(article.city),
        str(article.event_at.date())
        if article.event_at else ""
    ])

    return hashlib.sha256(
        base_text.encode("utf-8")
    ).hexdigest()


# --------------------------------------------------
# SOURCE NORMALIZATION
# --------------------------------------------------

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
        "new delhi television": "ndtv"
    }

    return aliases.get(source, source)


# --------------------------------------------------
# SAFE EVENT GROUPING
# --------------------------------------------------

def can_join_group(article, group_articles):

    """
    An article can join a group only if it matches
    every article already inside that group.

    This prevents transitive over-grouping.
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

    """
    Build conservative groups using complete-link matching.

    Every new article must match every existing group member.
    """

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

        # If more than one group matches, choose the group
        # with the strongest minimum pairwise similarity.
        matching_groups.sort(
            key=lambda item: item[1],
            reverse=True
        )

        selected_group_index = matching_groups[0][0]

        groups[selected_group_index].append(article)

    return groups


# --------------------------------------------------
# MAIN DEDUPLICATION ENGINE
# --------------------------------------------------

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
            "corroboration_candidates": 0
        }

    grouped_articles = build_event_groups(articles)

    event_groups = 0
    duplicate_count = 0
    corroboration_candidates = 0

    now = datetime.now(timezone.utc).replace(
        tzinfo=None
    )

    for group in grouped_articles:

        event_groups += 1

        # Select the article with the highest importance score.
        # Use the oldest article ID as a tie-breaker.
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

        # This is only a candidate, not proof of independent
        # reporting or verification.
        is_candidate = source_count >= 2

        if is_candidate:
            corroboration_candidates += 1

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
            else:
                article.event_match_score = article_similarity(
                    article,
                    canonical
                )

            article.verification_checked_at = now

            if is_candidate:

                article.verification_status = (
                    "candidate_corroborated"
                )

                article.verification_notes = (
                    f"Potentially reported by {source_count} "
                    f"distinct source names. Independent "
                    f"corroboration has not been verified."
                )

            else:

                article.verification_status = "pending"

                article.verification_notes = (
                    "Only one distinct source name found "
                    "in the current event group."
                )

    try:
        db.commit()

    except Exception:
        db.rollback()
        raise

    return {
        "articles_analyzed": len(articles),
        "event_groups": event_groups,
        "duplicate_articles": duplicate_count,
        "corroboration_candidates": corroboration_candidates
    }
