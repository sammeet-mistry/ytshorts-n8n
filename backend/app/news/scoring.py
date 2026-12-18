
import json
import math
import re

from app.ai.service import client
from app.config import settings


# =====================================================
# CONFIGURATION
# =====================================================

SCORE_LIMITS = {
    "public_impact_score": 25,
    "significance_score": 20,
    "recency_score": 20,
    "source_reliability_score": 20,
    "audience_interest_score": 15,
}

REQUIRED_FIELDS = tuple(SCORE_LIMITS.keys())

MODEL_KEEP_ALIVE = "10m"
MODEL_CONTEXT_SIZE = 4096
MAX_SUMMARY_LENGTH = 1200

# Number of attempts for a single article.
SINGLE_ARTICLE_RETRIES = 2

# Number of attempts for a batch before splitting it.
BATCH_RETRIES = 1


# =====================================================
# STRUCTURED OUTPUT SCHEMA
# =====================================================

def build_response_schema(article_count):

    properties = {
        field: {
            "type": "integer",
            "minimum": 0,
            "maximum": maximum,
        }
        for field, maximum in SCORE_LIMITS.items()
    }

    properties["scoring_reason"] = {
        "type": "string"
    }

    result_schema = {
        "type": "object",
        "properties": properties,
        "required": list(REQUIRED_FIELDS) + ["scoring_reason"],
        "additionalProperties": False,
    }

    return {
        "type": "object",
        "properties": {
            "results": {
                "type": "array",
                "items": result_schema,
                "minItems": article_count,
                "maxItems": article_count,
            }
        },
        "required": ["results"],
        "additionalProperties": False,
    }


# =====================================================
# INPUT PREPARATION
# =====================================================

def prepare_article(article):

    summary = article.get("summary")

    if summary:
        summary = str(summary).strip()[:MAX_SUMMARY_LENGTH]

    return {
        "title": str(article.get("title") or "")[:500],
        "source": str(article.get("source") or "")[:200],
        "summary": summary or "",
        "published_at": str(article.get("published_at") or ""),
        "latest_update_at": str(article.get("latest_update_at") or ""),
        "state": str(article.get("state") or ""),
        "city": str(article.get("city") or ""),
        "category": str(article.get("category") or ""),
    }


# =====================================================
# JSON EXTRACTION
# =====================================================

def extract_json(content):

    if not content or not str(content).strip():
        raise ValueError("Qwen returned an empty response.")

    content = str(content).strip()

    content = re.sub(
        r"^```(?:json)?\s*",
        "",
        content,
        flags=re.IGNORECASE,
    )

    content = re.sub(r"\s*```$", "", content)

    try:
        return json.loads(content)
    except json.JSONDecodeError:
        pass

    # Recovery for a response containing surrounding text.
    object_match = re.search(
        r"\{.*\}",
        content,
        re.DOTALL,
    )

    if object_match:
        try:
            return json.loads(object_match.group(0))
        except json.JSONDecodeError:
            pass

    raise ValueError(
        f"Qwen returned invalid JSON: {content[:700]}"
    )


# =====================================================
# RESPONSE VALIDATION
# =====================================================

def normalise_results(data, expected_count):

    if not isinstance(data, dict):
        raise ValueError(
            "Qwen response must be a JSON object."
        )

    results = data.get("results")

    if not isinstance(results, list):
        raise ValueError(
            "Qwen response does not contain a valid results array. "
            f"Returned keys: {list(data.keys())}"
        )

    if len(results) != expected_count:
        raise ValueError(
            f"Expected {expected_count} results, "
            f"received {len(results)}."
        )

    return results


def validate_analysis(result, index):

    if not isinstance(result, dict):
        raise ValueError(
            f"Invalid result object for article {index + 1}."
        )

    validated = {}

    for field, maximum in SCORE_LIMITS.items():

        value = result.get(field)

        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
        ):
            raise ValueError(
                f"Invalid or missing {field} "
                f"for article {index + 1}."
            )

        if not 0 <= value <= maximum:
            raise ValueError(
                f"{field} must be between 0 and {maximum}."
            )

        validated[field] = round(value)

    validated["scoring_reason"] = str(
        result.get("scoring_reason", "")
    ).strip()[:500]

    return validated


# =====================================================
# PROMPT
# =====================================================

def build_analysis_prompt(articles):

    compact_articles = [
        prepare_article(article)
        for article in articles
    ]

    article_count = len(compact_articles)

    return f"""
/no_think

You are the editorial analysis engine for INDIA IN 5 STORIES.

Analyse exactly {article_count} Indian news articles.

This is the first stage of a two-stage scoring system.
The system will calculate relative percentile scores later.

Analyse each article independently.

SCORING DIMENSIONS:

PUBLIC IMPACT: 0-25
How many people are affected and how serious are the consequences?

SIGNIFICANCE: 0-20
How important is the development to India, a state, district or city?

RECENCY: 0-20
Use the supplied publication and update timestamps.
Old events republished without meaningful updates should not
receive high recency assessments.

SOURCE RELIABILITY: 0-20
Assess the credibility of the supplied publication.
Do not invent independent corroboration.

AUDIENCE INTEREST: 0-15
Assess public relevance, urgency and likely audience interest.

STRICT RULES:

1. Analyse the actual event, not just the headline.
2. Do not invent facts, figures or corroboration.
3. Do not copy the input article objects into your output.
4. Do not return title, source, summary or location fields.
5. Do not calculate a final importance score.
6. Do not rank articles against one another.
7. Return exactly one result per input article.
8. Preserve the original input order.
9. Return all five numerical scoring fields.
10. Keep scoring_reason short and factual.
11. Use conservative scores when information is insufficient.

INPUT ARTICLES:

{json.dumps(compact_articles, ensure_ascii=False)}

Return the scoring results using the required JSON schema.
"""


# =====================================================
# MODEL RESPONSE
# =====================================================

def call_analysis_model(articles):

    if not articles:
        return []

    article_count = len(articles)

    prompt = build_analysis_prompt(articles)
    schema = build_response_schema(article_count)

    # Keep output bounded but allow enough room for all results.
    num_predict = min(
        1536,
        max(512, article_count * 160),
    )

    last_error = None

    for attempt in range(BATCH_RETRIES + 1):

        try:

            response = client.chat(
                model=settings.OLLAMA_MODEL,
                messages=[
                    {
                        "role": "user",
                        "content": prompt,
                    }
                ],
                format=schema,
                think=False,
                keep_alive=MODEL_KEEP_ALIVE,
                options={
                    "temperature": 0,
                    "num_ctx": MODEL_CONTEXT_SIZE,
                    "num_predict": num_predict,
                },
            )

            content = getattr(
                response.message,
                "content",
                "",
            ) or ""

            if not content.strip():

                raise ValueError(
                    "Qwen returned an empty response. "
                    f"Completion reason: "
                    f"{getattr(response, 'done_reason', 'unknown')}"
                )

            data = extract_json(content)

            results = normalise_results(
                data,
                article_count,
            )

            return results

        except Exception as error:

            last_error = error

            print(
                f"Qwen request attempt {attempt + 1}/"
                f"{BATCH_RETRIES + 1} failed for "
                f"{article_count} article(s): {error}"
            )

    raise RuntimeError(
        f"Qwen failed after {BATCH_RETRIES + 1} attempts "
        f"for {article_count} article(s): {last_error}"
    ) from last_error


# =====================================================
# SINGLE ARTICLE RECOVERY
# =====================================================

def analyse_single_article(article, original_index):

    last_error = None

    for attempt in range(SINGLE_ARTICLE_RETRIES + 1):

        try:

            results = call_analysis_model([article])

            if len(results) != 1:
                raise ValueError(
                    "Individual request returned an incorrect result count."
                )

            return validate_analysis(
                results[0],
                original_index,
            )

        except Exception as error:

            last_error = error

            print(
                f"Article {original_index + 1}: "
                f"individual attempt {attempt + 1}/"
                f"{SINGLE_ARTICLE_RETRIES + 1} failed: {error}"
            )

    raise RuntimeError(
        f"Analysis failed for article "
        f"{original_index + 1} after all retries: {last_error}"
    ) from last_error


# =====================================================
# RESILIENT BATCH PROCESSING
# =====================================================

def analyse_batch_resilient(articles, original_indices):

    if not articles:
        return []

    try:

        raw_results = call_analysis_model(articles)

    except Exception as batch_error:

        if len(articles) == 1:

            index = original_indices[0]

            print(
                f"Falling back to individual recovery "
                f"for article {index + 1}."
            )

            return [
                analyse_single_article(
                    articles[0],
                    index,
                )
            ]

        # Split failed batches instead of restarting
        # all articles individually.
        midpoint = len(articles) // 2

        print(
            f"Splitting failed batch of {len(articles)} "
            f"articles. Reason: {batch_error}"
        )

        left_results = analyse_batch_resilient(
            articles[:midpoint],
            original_indices[:midpoint],
        )

        right_results = analyse_batch_resilient(
            articles[midpoint:],
            original_indices[midpoint:],
        )

        return left_results + right_results

    validated_results = []

    for result, original_index in zip(
        raw_results,
        original_indices,
    ):

        try:

            validated = validate_analysis(
                result,
                original_index,
            )

        except Exception as error:

            print(
                f"Article {original_index + 1} failed validation: "
                f"{error}. Retrying individually."
            )

            validated = analyse_single_article(
                articles[original_indices.index(original_index)],
                original_index,
            )

        validated_results.append(validated)

    return validated_results


# =====================================================
# PUBLIC ANALYSIS ENTRY POINT
# =====================================================

def analyze_articles_batch(articles):

    if not articles:
        return []

    total = len(articles)

    print(
        f"\nStarting analysis of {total} articles..."
    )

    indices = list(range(total))

    results = analyse_batch_resilient(
        articles,
        indices,
    )

    if len(results) != total:

        raise RuntimeError(
            f"Analysis count mismatch: expected {total}, "
            f"received {len(results)}."
        )

    print(
        f"Successfully analysed {len(results)}/{total} articles."
    )

    return results


# =====================================================
# GLOBAL RELATIVE RANKING
# =====================================================

def calculate_relative_scores(articles):

    if not articles:
        return []

    for article in articles:

        for field in REQUIRED_FIELDS:

            value = getattr(article, field, None)

            if value is None:
                raise ValueError(
                    f"Article {article.id} is missing {field}."
                )

    def priority_index(article):

        return sum(
            getattr(article, field)
            for field in REQUIRED_FIELDS
        )

    ranked = sorted(
        articles,
        key=lambda article: (
            priority_index(article),
            article.id,
        ),
        reverse=True,
    )

    total = len(ranked)

    if total == 1:

        ranked[0].importance_score = 100
        return ranked

    index = 0

    while index < total:

        current_score = priority_index(
            ranked[index]
        )

        tie_end = index

        while (
            tie_end + 1 < total
            and priority_index(ranked[tie_end + 1])
            == current_score
        ):
            tie_end += 1

        average_rank = (index + tie_end) / 2

        relative_score = round(
            100 * (total - 1 - average_rank) / (total - 1)
        )

        for tied_index in range(index, tie_end + 1):

            ranked[tied_index].importance_score = (
                relative_score
            )

        index = tie_end + 1

    return ranked


# =====================================================
# BACKWARD COMPATIBILITY
# =====================================================

def score_articles_batch(articles):
    """
    Maintains compatibility with existing imports.
    Performs analysis only.
    Relative ranking must happen after the complete pool
    has been analysed.
    """

    return analyze_articles_batch(articles)
