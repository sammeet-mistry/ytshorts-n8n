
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

    # Normalize common wording differences used by separate
    # publishers when reporting the same incident.
    aliases = {
        "explosion": "blast",
        "explosions": "blast",
        "colliery": "mine",
        "coalfield": "mine",
        "bengal": "west bengal",
    }

    words = [aliases.get(word, word) for word in value.split()]
    return " ".join(words)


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
    """
    Compare the complete event context, not just headline wording.
    URL slugs often retain the core incident/location terms even
    when an article's headline focuses on a later development.
    """
    first_title = first.title or ""
    second_title = second.title or ""

    first_summary = first.summary or first.event_description or ""
    second_summary = second.summary or second.event_description or ""

    first_url = first.url or ""
    second_url = second.url or ""

    title_score = text_similarity(first_title, second_title)

    summary_score = text_similarity(
        first_summary,
        second_summary
    ) if first_summary and second_summary else title_score

    url_score = text_similarity(first_url, second_url)

    # Headline remains the strongest signal; URL and summary help
    # connect follow-up reports whose headlines emphasize different
    # consequences of the same event.
    return (
        title_score * 0.60
        + summary_score * 0.20
        + url_score * 0.20
    )

