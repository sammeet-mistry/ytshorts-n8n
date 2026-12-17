
import json
import re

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
    "audience_interest_score": 15
}


# =====================================================
# JSON EXTRACTION
# =====================================================

def extract_json(content):
    """Extract valid JSON from Qwen's response."""

    if not content or not content.strip():
        raise ValueError("Qwen returned an empty response.")

    content = content.strip()

    # Remove Markdown code fences
    content = re.sub(
        r"^```(?:json)?\s*",
        "",
        content
    )

    content = re.sub(
        r"\s*```$",
        "",
        content
    )

    try:
        return json.loads(content)

    except json.JSONDecodeError:
        pass

    # Try extracting JSON object from surrounding text
    match = re.search(
        r"\{.*\}",
        content,
        re.DOTALL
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
# SCORE VALIDATION
# =====================================================

def validate_score(result, index):
    """Validate one article's score and calculate total."""

    if not isinstance(result, dict):
        raise ValueError(
            f"Invalid scoring result at index {index}."
        )

    scores = {}

    for field, maximum in SCORE_LIMITS.items():

        value = result.get(field)

        if isinstance(value, bool) or not isinstance(
            value, (int, float)
        ):
            raise ValueError(
                f"Invalid or missing field '{field}' "
                f"for article {index + 1}."
            )

        scores[field] = max(
            0,
            min(maximum, round(value))
        )

    # Calculate total score out of 100
    scores["importance_score"] = sum(
        scores[field]
        for field in SCORE_LIMITS
    )

    scores["scoring_reason"] = str(
        result.get("scoring_reason", "")
    )

    return scores


# =====================================================
# BATCH SCORING ENGINE
# =====================================================

def score_articles_batch(articles):
    """
    Score multiple news articles using local Qwen3.

    Returns:
        A list containing one validated score dictionary
        for each supplied article.
    """

    if not articles:
        return []

    article_count = len(articles)

    print(
        f"\nStarting Qwen scoring for {article_count} articles..."
    )

    # -------------------------------------------------
    # BUILD PROMPT
    # -------------------------------------------------

    prompt = f"""
/no_think

You are an editorial scoring assistant for India in 5 Stories.

Evaluate every supplied news article independently.

SCORING RUBRIC:

1. Public impact: 0 to 25
2. National/state significance: 0 to 20
3. Recency: 0 to 20
4. Source reliability: 0 to 20
5. Audience interest: 0 to 15

EDITORIAL RULES:

- Score exactly {article_count} articles.
- Preserve the original article order.
- Use only the supplied information.
- Never invent facts, dates or sources.
- A single article does not establish independent corroboration.
- Score source reliability conservatively when verification is absent.
- Do not reward old events merely because an article was republished.
- Explain uncertainty in scoring_reason.
- All score fields must be integers.
- Return valid JSON only.
- Do not include Markdown or additional explanations.

ARTICLES:

{json.dumps(articles, ensure_ascii=False, default=str)}

REQUIRED JSON STRUCTURE:

{{
    "results": [
        {{
            "public_impact_score": 0,
            "significance_score": 0,
            "recency_score": 0,
            "source_reliability_score": 0,
            "audience_interest_score": 0,
            "scoring_reason": "Short explanation"
        }}
    ]
}}
"""

    # -------------------------------------------------
    # CALL LOCAL QWEN MODEL
    # -------------------------------------------------

    try:

        response = client.chat(
            model=settings.OLLAMA_MODEL,

            # Explicitly disable Qwen thinking mode
            think=False,

            # Request structured JSON
            format="json",

            options={
                "temperature": 0,
                "num_ctx": 4096,
                "num_predict": 2048
            },

            messages=[
                {
                    "role": "user",
                    "content": prompt
                }
            ]
        )

    except Exception as error:

        raise RuntimeError(
            f"Ollama scoring request failed: {str(error)}"
        ) from error

    # -------------------------------------------------
    # EXTRACT MODEL RESPONSE
    # -------------------------------------------------

    content = (
        getattr(response.message, "content", "") or ""
    )

    thinking = (
        getattr(response.message, "thinking", "") or ""
    )

    if not content.strip():

        done_reason = getattr(
            response,
            "done_reason",
            "unknown"
        )

        raise ValueError(
            "Qwen returned an empty final response. "
            f"Thinking length: {len(thinking)} characters. "
            f"Completion reason: {done_reason}. "
            "Check Ollama version, model output and generation limits."
        )

    print(
        f"Qwen response received: {len(content)} characters."
    )

    # -------------------------------------------------
    # PARSE JSON
    # -------------------------------------------------

    data = extract_json(content)

    if not isinstance(data, dict):

        raise ValueError(
            "Qwen response must be a JSON object."
        )

    raw_results = data.get("results")

    if not isinstance(raw_results, list):

        raise ValueError(
            "Qwen response does not contain a valid results list."
        )

    # -------------------------------------------------
    # VERIFY RESULT COUNT
    # -------------------------------------------------

    if len(raw_results) != article_count:

        raise ValueError(
            f"Expected {article_count} scores, "
            f"but Qwen returned {len(raw_results)}."
        )

    # -------------------------------------------------
    # VALIDATE ALL RESULTS
    # -------------------------------------------------

    validated_results = []

    for index, result in enumerate(raw_results):

        scores = validate_score(
            result,
            index
        )

        validated_results.append(scores)

        print(
            f"Article {index + 1}: "
            f"{scores['importance_score']}/100"
        )

    print(
        f"Successfully scored {len(validated_results)} articles."
    )

    return validated_results
