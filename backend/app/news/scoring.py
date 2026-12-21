
import json
import re
import math

from datetime import datetime, timedelta, timezone

from app.ai.service import client
from app.config import settings


# =====================================================
# ANALYSIS DIMENSIONS
# =====================================================

SCORE_LIMITS = {
    "public_impact_score": 25,
    "significance_score": 20,
    "recency_score": 20,
    "source_reliability_score": 20,
    "audience_interest_score": 15,
}

# Source reliability is a qualification gate, not an
# importance multiplier.
MINIMUM_SOURCE_RELIABILITY = 12

# Final importance weights.
IMPORTANCE_WEIGHTS = {
    "public_impact": 0.25,
    "significance": 0.25,
    "recency": 0.25,
    "audience_interest": 0.25,
}


SCORING_GUIDELINES = """
Analyse the following dimensions carefully.

PUBLIC IMPACT — 0 TO 25
Assess how many people, communities, institutions or regions
are affected and how serious the consequences are.

NATIONAL/STATE SIGNIFICANCE — 0 TO 20
Assess the importance of the actual development to India,
a state, a district or a city.

RECENCY — 0 TO 20
Provide a preliminary assessment using supplied timestamps.
The application will calculate the final recency score
deterministically from timestamps.

SOURCE RELIABILITY — 0 TO 20
Assess the credibility of the supplied publication or source.
Do not assume independent corroboration unless supplied.

AUDIENCE INTEREST — 0 TO 15
Assess the likely public relevance, urgency and interest
of the actual development.

IMPORTANT:
These five values are analytical signals only.
Do not calculate a final importance score.
Do not rank articles against one another.
Do not automatically reward dramatic headlines.
Do not invent facts, statistics, locations or sources.
If information is insufficient, assess conservatively.
"""


# =====================================================
# TIMESTAMP NORMALIZATION
# =====================================================

def normalize_timestamp(value):
    """
    Normalize datetime or ISO timestamp values to UTC-naive
    datetime objects.

    Returns None when the value is missing or invalid.
    """

    if value is None:
        return None

    if isinstance(value, str):
        value = value.strip()

        if not value:
            return None

        try:
            value = datetime.fromisoformat(
                value.replace("Z", "+00:00")
            )
        except ValueError:
            return None

    if not isinstance(value, datetime):
        return None

    if value.tzinfo is not None:
        return value.astimezone(
            timezone.utc
        ).replace(tzinfo=None)

    return value


# =====================================================
# SCORE VALUE VALIDATION
# =====================================================

def validate_score_value(value, field, maximum):
    """
    Validate a numerical scoring dimension.

    Returns a float after validation so Pylance and the
    calculation functions can safely use the value.
    """

    if value is None:
        raise ValueError(
            f"Missing {field}."
        )

    if isinstance(value, bool) or not isinstance(
        value, (int, float)
    ):
        raise ValueError(
            f"{field} must be a numerical value."
        )

    numeric_value = float(value)

    if not math.isfinite(numeric_value):
        raise ValueError(
            f"{field} must be a finite number."
        )

    if not 0 <= numeric_value <= maximum:
        raise ValueError(
            f"{field} must be between 0 and {maximum}."
        )

    return numeric_value


# =====================================================
# RECENCY CALCULATION
# =====================================================

def is_meaningful_update(article):

    value = str(
        getattr(article, "meaningful_update", "") or ""
    ).strip().casefold()

    return value in {
        "true",
        "yes",
        "meaningful",
        "significant",
        "updated",
        "confirmed",
    }


def get_recency_timestamp(article):
    """
    Use publication time by default.

    An update timestamp replaces publication time only when
    the article has a confirmed meaningful update.

    This prevents routine republication from making old news
    appear fresh.
    """

    published_at = normalize_timestamp(
        getattr(article, "published_at", None)
    )

    latest_update_at = normalize_timestamp(
        getattr(article, "latest_update_at", None)
    )

    if (
        latest_update_at is not None
        and is_meaningful_update(article)
    ):
        if published_at is None:
            return latest_update_at

        return max(published_at, latest_update_at)

    return published_at


def calculate_recency_score(article, now=None):
    """
    Return a deterministic recency score from 0 to 100.

    Age is calculated from the publication timestamp, or
    a confirmed meaningful update timestamp.

    Bands:
      0–1 hour:    100
      1–3 hours:    90
      3–6 hours:    80
      6–12 hours:   65
      12–18 hours:  50
      18–24 hours:  35
      Over 24h:      0
    """

    if now is None:
        now = datetime.now(timezone.utc)

    now = normalize_timestamp(now)

    # Both timestamps must be valid before subtraction.
    if now is None:
        return 0

    timestamp = get_recency_timestamp(article)

    if timestamp is None:
        return 0

    age = now - timestamp

    # Future publication timestamps are not trusted.
    if age < timedelta(0):
        return 0

    if age <= timedelta(hours=1):
        return 100

    if age <= timedelta(hours=3):
        return 90

    if age <= timedelta(hours=6):
        return 80

    if age <= timedelta(hours=12):
        return 65

    if age <= timedelta(hours=18):
        return 50

    if age <= timedelta(hours=24):
        return 35

    return 0


# =====================================================
# FINAL ABSOLUTE IMPORTANCE SCORE
# =====================================================

def calculate_importance_score(article, now=None):
    """
    Calculate an absolute editorial score from 0 to 100.

    The score is independent of how many other articles
    happen to exist in the database.

    Public impact:      25%
    Significance:       25%
    Recency:            25%
    Audience interest:  25%

    Source reliability remains a separate qualification gate.
    """

    public_impact = validate_score_value(
        getattr(article, "public_impact_score", None),
        "public_impact_score",
        25,
    )

    significance = validate_score_value(
        getattr(article, "significance_score", None),
        "significance_score",
        20,
    )

    audience_interest = validate_score_value(
        getattr(article, "audience_interest_score", None),
        "audience_interest_score",
        15,
    )

    source_reliability = validate_score_value(
        getattr(article, "source_reliability_score", None),
        "source_reliability_score",
        20,
    )

    # Source reliability is intentionally not included
    # in the importance calculation.
    #
    # It is checked separately by the selection layer.

    _ = source_reliability

    if now is None:
        now = datetime.now(timezone.utc)

    recency = calculate_recency_score(
        article,
        now,
    )

    # Preserve the existing database field's 0–20 scale.
    article.recency_score = round(recency * 0.20)

    # Normalise each analytical dimension to 0–100.
    public_impact_normalized = (
        public_impact / 25
    ) * 100

    significance_normalized = (
        significance / 20
    ) * 100

    audience_normalized = (
        audience_interest / 15
    ) * 100

    final_score = (
        public_impact_normalized
        * IMPORTANCE_WEIGHTS["public_impact"]

        + significance_normalized
        * IMPORTANCE_WEIGHTS["significance"]

        + recency
        * IMPORTANCE_WEIGHTS["recency"]

        + audience_normalized
        * IMPORTANCE_WEIGHTS["audience_interest"]
    )

    article.importance_score = max(
        0,
        min(100, round(final_score)),
    )

    return article.importance_score


# =====================================================
# EDITORIAL CLASSIFICATION
# =====================================================

def classify_importance(score):

    if score is None:
        return "unscored"

    if score >= 85:
        return "exceptional"

    if score >= 70:
        return "high"

    if score >= 55:
        return "moderate"

    if score >= 40:
        return "low"

    return "weak"


# =====================================================
# JSON EXTRACTION
# =====================================================

def extract_json(content):

    if not content or not content.strip():
        raise ValueError(
            "Qwen returned an empty response."
        )

    content = content.strip()

    content = re.sub(
        r"^```(?:json)?\s*",
        "",
        content,
        flags=re.IGNORECASE,
    )

    content = re.sub(
        r"\s*```$",
        "",
        content,
    )

    try:
        return json.loads(content)

    except json.JSONDecodeError:
        pass

    match = re.search(
        r"\{.*\}",
        content,
        re.DOTALL,
    )

    if match:
        try:
            return json.loads(match.group(0))

        except json.JSONDecodeError:
            pass

    raise ValueError(
        f"Invalid JSON returned by Qwen: {content[:1000]}"
    )


# =====================================================
# ANALYSIS VALIDATION
# =====================================================

def validate_analysis(result, index):

    if not isinstance(result, dict):
        raise ValueError(
            f"Invalid analysis result at index {index}."
        )

    validated = {}

    for field, maximum in SCORE_LIMITS.items():

        value = result.get(field)

        if isinstance(value, bool) or not isinstance(
            value, (int, float)
        ):
            raise ValueError(
                f"Invalid or missing field '{field}' "
                f"for article {index + 1}."
            )

        if not math.isfinite(value):
            raise ValueError(
                f"'{field}' must be a finite number "
                f"for article {index + 1}."
            )

        if not 0 <= value <= maximum:
            raise ValueError(
                f"'{field}' is outside its allowed range "
                f"for article {index + 1}."
            )

        validated[field] = round(value)

    validated["scoring_reason"] = str(
        result.get("scoring_reason", "")
    ).strip()[:1000]

    return validated


# =====================================================
# ANALYSIS PROMPT
# =====================================================

def build_analysis_prompt(articles):

    article_count = len(articles)

    return f"""
/no_think

You are the news analysis engine for INDIA IN 5 STORIES.

Analyse exactly {article_count} articles.

This is the analytical stage only. The application calculates
the final importance score separately.

ANALYSIS DIMENSIONS:

{SCORING_GUIDELINES}

RULES:

1. Analyse the actual event, not just its headline.
2. Distinguish routine updates from important developments.
3. Consider public impact and geographical significance.
4. Consider the supplied timestamps.
5. Evaluate source reliability separately.
6. Do not assume facts that are not supplied.
7. Do not invent corroboration.
8. Do not rank articles against one another.
9. Do not calculate a final total.
10. Return exactly one result per article.
11. Preserve the original article order.
12. All five analytical values must be integers.

ARTICLES:

{json.dumps(articles, ensure_ascii=False, default=str)}

RETURN ONLY THIS JSON:

{{
    "results": [
        {{
            "public_impact_score": 0,
            "significance_score": 0,
            "recency_score": 0,
            "source_reliability_score": 0,
            "audience_interest_score": 0,
            "scoring_reason": "Short factual analysis"
        }}
    ]
}}
"""


# =====================================================
# STRUCTURED OUTPUT SCHEMA
# =====================================================

def build_analysis_schema():
    """Constrain Ollama/Qwen to the exact structure the scorer consumes."""
    score_properties = {
        "public_impact_score": {"type": "integer", "minimum": 0, "maximum": 25},
        "significance_score": {"type": "integer", "minimum": 0, "maximum": 20},
        "recency_score": {"type": "integer", "minimum": 0, "maximum": 20},
        "source_reliability_score": {"type": "integer", "minimum": 0, "maximum": 20},
        "audience_interest_score": {"type": "integer", "minimum": 0, "maximum": 15},
        "scoring_reason": {"type": "string"},
    }

    return {
        "type": "object",
        "properties": {
            "results": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": score_properties,
                    "required": list(score_properties.keys()),
                    "additionalProperties": False,
                },
            }
        },
        "required": ["results"],
        "additionalProperties": False,
    }


# =====================================================
# QWEN ANALYSIS REQUEST
# =====================================================

def call_analysis_model(articles):

    prompt = build_analysis_prompt(articles)

    try:
        response = client.chat(
            model=settings.OLLAMA_MODEL,
            think=False,
            # JSON Schema is stricter than format="json" and prevents
            # Qwen from returning an object without the required results array.
            format=build_analysis_schema(),
            options={
                "temperature": 0,
                "num_ctx": 8192,
                "num_predict": 4096,
            },
            messages=[
                {
                    "role": "user",
                    "content": prompt,
                }
            ],
        )

    except Exception as error:
        raise RuntimeError(
            f"Ollama analysis request failed: {error}"
        ) from error

    content = (
        getattr(response.message, "content", "") or ""
    )

    if not content.strip():

        done_reason = getattr(
            response,
            "done_reason",
            "unknown",
        )

        raise ValueError(
            "Qwen returned an empty response. "
            f"Completion reason: {done_reason}."
        )

    data = extract_json(content)

    if not isinstance(data, dict):
        raise ValueError(
            "Qwen response must be a JSON object."
        )

    results = data.get("results")

    if not isinstance(results, list):
        returned_keys = ", ".join(str(key) for key in data.keys())
        raise ValueError(
            "Qwen returned valid JSON but omitted the required "
            "'results' array. "
            f"Returned keys: [{returned_keys}]. "
            f"Response preview: {content[:500]}"
        )

    if len(results) != len(articles):
        raise ValueError(
            f"Expected {len(articles)} analyses, "
            f"received {len(results)}."
        )

    return results


# =====================================================
# BATCH ANALYSIS
# =====================================================

def analyze_articles_batch(articles):
    """
    Analyse articles independently.

    No final importance score is calculated here.
    """

    if not articles:
        return []

    print(
        f"\nAnalysing {len(articles)} news articles..."
    )

    try:

        raw_results = call_analysis_model(articles)

        results = [
            validate_analysis(result, index)
            for index, result in enumerate(raw_results)
        ]

    except Exception as batch_error:

        print(
            f"Batch analysis failed: {batch_error}"
        )

        print(
            "Retrying articles individually..."
        )

        results = []

        for index, article in enumerate(articles):

            try:

                raw = call_analysis_model([article])

                if len(raw) != 1:
                    raise ValueError(
                        "Individual analysis returned invalid count."
                    )

                results.append(
                    validate_analysis(raw[0], index)
                )

            except Exception as error:

                raise RuntimeError(
                    f"Analysis failed for article {index + 1}: "
                    f"{error}"
                ) from error

    print(
        f"Successfully analysed {len(results)} articles."
    )

    return results


# =====================================================
# ABSOLUTE SCORING — BACKWARD COMPATIBILITY
# =====================================================

def calculate_relative_scores(articles):
    """
    Backward-compatible function name.

    The old percentile-based ranking has been removed.
    Every article now receives an independent absolute score.

    This function does not call Qwen.
    """

    if not articles:
        return []

    now = datetime.now(timezone.utc)

    required_fields = (
        "public_impact_score",
        "significance_score",
        "source_reliability_score",
        "audience_interest_score",
    )

    for article in articles:

        for field in required_fields:

            if getattr(article, field, None) is None:
                raise ValueError(
                    f"Article {article.id} has not been fully analysed. "
                    f"Missing {field}."
                )

    for article in articles:

        calculate_importance_score(
            article,
            now,
        )

    return sorted(
        articles,
        key=lambda article: (
            article.importance_score or 0,
            getattr(article, "id", None) or 0,
        ),
        reverse=True,
    )


def calculate_absolute_scores(articles):
    """
    Preferred new function name.
    """

    return calculate_relative_scores(articles)


# =====================================================
# BACKWARD-COMPATIBILITY ALIAS
# =====================================================

def score_articles_batch(articles):
    """
    Keep the old function name available.

    It performs analysis only. Final absolute scoring is
    performed after analysis has completed.
    """

    return analyze_articles_batch(articles)
