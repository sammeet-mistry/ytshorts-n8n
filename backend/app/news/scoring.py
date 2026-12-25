
import json
import re
from typing import Any

from app.ai.service import client
from app.config import settings


# =====================================================
# EDITORIAL SCORING RUBRIC — TOTAL 100
# =====================================================

SCORE_LIMITS = {
    "public_impact_score": 25,
    "significance_score": 20,
    "recency_score": 20,
    "source_reliability_score": 20,
    "audience_interest_score": 15,
}


SCORING_GUIDELINES = """
PUBLIC IMPACT — 0 TO 25
0-5: Very limited impact on a few individuals.
6-10: Localised impact on a small community.
11-15: Meaningful impact on a city, district or sizeable group.
16-20: Major impact on a state or large population.
21-25: Widespread national impact or serious consequences.

NATIONAL/STATE SIGNIFICANCE — 0 TO 20
0-4: Routine or minor development.
5-8: Moderately relevant local development.
9-12: Important development for a district or city.
13-16: Major state-level development.
17-20: Major national development or historically significant event.

RECENCY — 0 TO 20
Use supplied publication and update timestamps.
20: Within the last 6 hours.
16-19: Within 6-12 hours.
11-15: Within 12-18 hours.
6-10: Within 18-24 hours.
1-5: Older than 24 hours or unclear recency.
0: Clearly outdated coverage without meaningful updates.

Do not confuse event date with publication date.

SOURCE RELIABILITY — 0 TO 20
17-20: Established publication or official source.
13-16: Recognised regional or digital news organisation.
9-12: Limited information or uncertain reputation.
5-8: Weak sourcing.
0-4: Unclear or highly questionable source.

Do not invent independent corroboration.

AUDIENCE INTEREST — 0 TO 15
0-3: Little general audience interest.
4-6: Limited local or specialist interest.
7-9: Broad regional interest.
10-12: Strong public interest.
13-15: Exceptional interest or urgency.
"""


# =====================================================
# LOW-MEMORY OLLAMA CONFIGURATION
# =====================================================

MODEL_OPTIONS = {
    "temperature": 0,
    "num_ctx": 2048,
    "num_predict": 1024,
    "num_batch": 128,
}


# =====================================================
# JSON EXTRACTION
# =====================================================

def extract_json(content: str) -> Any:

    if not content or not content.strip():
        raise ValueError("Qwen returned an empty response.")

    content = content.strip()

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

    # Find the first complete JSON object.
    decoder = json.JSONDecoder()

    for index, character in enumerate(content):

        if character == "{":

            try:
                result, _ = decoder.raw_decode(content[index:])
                return result

            except json.JSONDecodeError:
                continue

    raise ValueError(
        f"Could not extract JSON from Qwen response: {content[:2000]}"
    )


# =====================================================
# NORMALISE MODEL RESPONSE
# =====================================================

def normalise_results(data: Any) -> list:
    """
    Accept supported response structures without inventing scores.

    Supported:
    {"results": [...]}
    {"scores": [...]}
    {"articles": [...]}
    [...]
    """

    if isinstance(data, list):
        return data

    if not isinstance(data, dict):

        raise ValueError(
            f"Unexpected Qwen response type: {type(data).__name__}"
        )

    for key in ("results", "scores", "articles"):

        value = data.get(key)

        if isinstance(value, list):
            return value

    # Support a single score object for a single-article request.
    required_fields = set(SCORE_LIMITS)

    if required_fields.issubset(data.keys()):
        return [data]

    raise ValueError(
        "Qwen response has no recognised scoring list. "
        f"Available keys: {list(data.keys())}. "
        f"Response: {json.dumps(data, ensure_ascii=False, default=str)[:3000]}"
    )


# =====================================================
# SCORE VALIDATION
# =====================================================

def validate_score(result: dict, index: int) -> dict:

    if not isinstance(result, dict):

        raise ValueError(
            f"Invalid scoring result for article {index + 1}."
        )

    scores = {}

    for field, maximum in SCORE_LIMITS.items():

        value = result.get(field)

        if isinstance(value, bool) or not isinstance(value, (int, float)):

            raise ValueError(
                f"Missing or invalid '{field}' for article {index + 1}."
            )

        if not 0 <= value <= maximum:

            raise ValueError(
                f"'{field}' outside allowed range for article {index + 1}."
            )

        scores[field] = round(value)

    scores["importance_score"] = sum(
        scores[field] for field in SCORE_LIMITS
    )

    scores["scoring_reason"] = str(
        result.get("scoring_reason", "")
    ).strip()[:1000]

    return scores


# =====================================================
# PROMPT BUILDER
# =====================================================

def build_scoring_prompt(articles: list) -> str:

    article_count = len(articles)

    return f"""
/no_think

You are the priority-scoring engine for Publicnewsbrief.com.

Score each supplied Indian news article independently.

Evaluate exactly {article_count} articles.

SCORING RUBRIC:

{SCORING_GUIDELINES}

RULES:

1. Score the actual development, not headline drama.
2. Do not give every article a high score.
3. Nationally important developments should outrank routine news.
4. Serious state-level developments can still score highly.
5. Use supplied timestamps for recency.
6. Never invent event dates, statistics or sources.
7. Assess source reliability separately from public impact.
8. Do not invent corroboration.
9. Preserve input order.
10. Return exactly one result per article.
11. Every component score must be an integer.
12. importance_score is calculated by the application.
13. Return ONLY JSON.
14. The JSON must contain a top-level "results" array.

ARTICLES:

{json.dumps(articles, ensure_ascii=False, default=str)}

REQUIRED RESPONSE:

{{
    "results": [
        {{
            "public_impact_score": 0,
            "significance_score": 0,
            "recency_score": 0,
            "source_reliability_score": 0,
            "audience_interest_score": 0,
            "scoring_reason": "Short factual explanation"
        }}
    ]
}}
"""


# =====================================================
# MODEL REQUEST
# =====================================================

def call_scoring_model(articles: list) -> list:

    if not articles:
        return []

    prompt = build_scoring_prompt(articles)

    model_name = settings.OLLAMA_MODEL

    print(
        f"\nStarting Ollama scoring with model: {model_name}",
        flush=True,
    )

    print(
        "Inference mode: Ollama automatic device selection",
        flush=True,
    )

    try:

        response = client.chat(
            model=model_name,
            think=False,
            format="json",
            options=MODEL_OPTIONS,
            messages=[
                {
                    "role": "user",
                    "content": prompt,
                }
            ],
        )

    except Exception as error:

        raise RuntimeError(
            f"Ollama request failed: "
            f"{type(error).__name__}: {error}"
        ) from error

    message = getattr(response, "message", None)

    content = getattr(message, "content", "") or ""

    print(
        "\n========== QWEN RAW RESPONSE ==========",
        flush=True,
    )

    print(repr(content[:4000]), flush=True)

    print(
        "=======================================\n",
        flush=True,
    )

    if not content.strip():
        raise ValueError("Qwen returned an empty response.")

    data = extract_json(content)

    results = normalise_results(data)

    if len(results) != len(articles):

        raise ValueError(
            f"Expected {len(articles)} scores "
            f"but received {len(results)}."
        )

    return results


# =====================================================
# SINGLE ARTICLE SCORING
# =====================================================

def score_single_article(article: dict, index: int) -> dict:

    print(
        f"\nScoring article {index + 1} individually...",
        flush=True,
    )

    results = call_scoring_model([article])

    if len(results) != 1:

        raise ValueError(
            "Individual scoring returned an invalid count."
        )

    return validate_score(results[0], index)


# =====================================================
# SEQUENTIAL SCORING ENGINE
# =====================================================

def score_articles_batch(articles: list) -> list:

    if not articles:
        return []

    total_articles = len(articles)

    print(
        f"Starting batch Qwen scoring for {total_articles} articles...",
        flush=True,
    )

    # Prefer one model request for the complete batch. If Qwen returns
    # malformed or incomplete batch output, retain the existing safe
    # single-article path as a fallback.
    try:
        raw_results = call_scoring_model(articles)
        validated_results = [
            validate_score(result, index)
            for index, result in enumerate(raw_results)
        ]

        print(
            f"Batch scoring succeeded: {len(validated_results)} "
            "articles scored in one Ollama request.",
            flush=True,
        )
        return validated_results

    except Exception as batch_error:
        print(
            "Batch scoring failed; falling back to individual requests. "
            f"Reason: {type(batch_error).__name__}: {batch_error}",
            flush=True,
        )

    validated_results = []

    for index, article in enumerate(articles):
        try:
            print(
                f"Fallback progress: {index + 1}/{total_articles}",
                flush=True,
            )
            scores = score_single_article(article, index)
            validated_results.append(scores)

            print(
                f"Article {index + 1}: "
                f"{scores['importance_score']}/100",
                flush=True,
            )

        except Exception as error:
            print(
                f"SCORING ERROR — ARTICLE {index + 1}: "
                f"{type(error).__name__}: {error}",
                flush=True,
            )
            raise RuntimeError(
                f"Scoring failed for article {index + 1}: "
                f"{type(error).__name__}: {error}"
            ) from error

    print(
        f"Fallback scoring completed: {len(validated_results)} "
        f"out of {total_articles} articles.",
        flush=True,
    )
    return validated_results
