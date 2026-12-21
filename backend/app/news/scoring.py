
import json
import re

from app.ai.service import client
from app.config import settings


# =====================================================
# EDITORIAL SCORING RUBRIC â€” TOTAL 100
# =====================================================

SCORE_LIMITS = {
    "public_impact_score": 25,
    "significance_score": 20,
    "recency_score": 20,
    "source_reliability_score": 20,
    "audience_interest_score": 15
}


SCORING_GUIDELINES = """
PUBLIC IMPACT â€” 0 TO 25
0-5: Very limited impact on a few individuals.
6-10: Localised impact on a small community.
11-15: Meaningful impact on a city, district or sizeable group.
16-20: Major impact on a state or large population.
21-25: Widespread national impact or serious consequences.

NATIONAL/STATE SIGNIFICANCE â€” 0 TO 20
0-4: Routine or minor development.
5-8: Moderately relevant local development.
9-12: Important development for a district or city.
13-16: Major state-level development.
17-20: Major national development or historically significant event.

RECENCY â€” 0 TO 20
Use the supplied publication and update timestamps.
20: Published or meaningfully updated within the last 6 hours.
16-19: Within 6-12 hours.
11-15: Within 12-18 hours.
6-10: Within 18-24 hours.
1-5: Older than 24 hours or unclear recency.
0: Clearly outdated coverage with no meaningful new development.

Do not confuse the original event date with the publication date.
Do not award a high recency score simply because an old event
has been republished without a meaningful update.

SOURCE RELIABILITY â€” 0 TO 20
17-20: Established publication or official source.
13-16: Recognised regional or digital news organisation.
9-12: Source with limited information or uncertain reputation.
5-8: Weak sourcing or insufficient supporting information.
0-4: Unclear, highly questionable or unsupported source.

Do not claim independent corroboration unless it is supplied.

AUDIENCE INTEREST â€” 0 TO 15
0-3: Little general audience interest.
4-6: Limited interest within a small locality or specialist group.
7-9: Relevant to a broad regional audience.
10-12: Strong public interest or compelling development.
13-15: Exceptional interest, urgency or widespread relevance.
"""


# =====================================================
# JSON EXTRACTION
# =====================================================

def extract_json(content):
    """Extract valid JSON from the model response."""

    if not content or not content.strip():
        raise ValueError("Qwen returned an empty response.")

    content = content.strip()

    content = re.sub(
        r"^```(?:json)?\s*",
        "",
        content,
        flags=re.IGNORECASE
    )

    content = re.sub(r"\s*```$", "", content)

    try:
        return json.loads(content)
    except json.JSONDecodeError:
        pass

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
    """Validate one article's component scores and total."""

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

        if not 0 <= value <= maximum:
            raise ValueError(
                f"Score '{field}' is outside its allowed range "
                f"for article {index + 1}."
            )

        scores[field] = round(value)

    scores["importance_score"] = sum(
        scores[field]
        for field in SCORE_LIMITS
    )

    scores["scoring_reason"] = str(
        result.get("scoring_reason", "")
    ).strip()[:1000]

    return scores


# =====================================================
# PROMPT BUILDER
# =====================================================

def build_scoring_prompt(articles):
    """Build a consistent scoring prompt."""

    article_count = len(articles)

    return f"""
/no_think

You are the priority-scoring engine for INDIA IN 5 STORIES.

Your task is to identify which Indian news developments deserve
the highest priority for an automated YouTube Shorts news channel.

You are NOT writing an editorial article.
You are NOT selecting stories yet.
You are scoring each supplied article independently.

Evaluate exactly {article_count} articles.

SCORING CRITERIA:

{SCORING_GUIDELINES}

IMPORTANT SCORING RULES:

1. Score the actual development, not just the headline wording.
2. A dramatic headline does not automatically make a story important.
3. Do not give every article a high score.
4. Routine announcements, minor incidents and ordinary updates
   should receive appropriately low scores.
5. Nationally important developments should generally outrank
   routine local developments.
6. Serious state-level developments can still receive high scores.
7. Do not confuse publication date with event date.
8. Use the supplied timestamps to assess recency.
9. If the event date is unclear, do not invent one.
10. Evaluate source reliability separately from public impact.
11. Do not assume multiple publications have independently
    corroborated an event unless that information is supplied.
12. Do not invent facts, statistics, locations or sources.
13. If information is insufficient, score conservatively and
    explain the uncertainty.
14. Preserve the exact input order.
15. Return one result for every input article.
16. All component scores must be integers.
17. importance_score must be the sum of the five components.
    Do not calculate or return a different total.

ARTICLES:

{json.dumps(articles, ensure_ascii=False, default=str)}

RETURN ONLY THIS JSON STRUCTURE:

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

def call_scoring_model(articles):
    """Send a batch of articles to local Qwen."""

    prompt = build_scoring_prompt(articles)

    try:
        response = client.chat(
            model=settings.OLLAMA_MODEL,
            think=False,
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
            f"Ollama scoring request failed: "
            f"{type(error).__name__}: {error}"
        ) from error

    try:
        message = getattr(response, "message", None)
        content = getattr(message, "content", "") or ""

    except Exception as error:
        raise RuntimeError(
            f"Could not read Ollama response: "
            f"{type(error).__name__}: {error}"
        ) from error

    if not content.strip():

        done_reason = getattr(
            response,
            "done_reason",
            "unknown"
        )

        raise ValueError(
            "Qwen returned an empty response. "
            f"Completion reason: {done_reason}."
        )

    data = extract_json(content)

    if not isinstance(data, dict):
        raise ValueError("Qwen response must be a JSON object.")

    results = data.get("results")

    if not isinstance(results, list):
        raise ValueError("Qwen response has no valid results list.")

    if len(results) != len(articles):
        raise ValueError(
            f"Expected {len(articles)} scores, "
            f"received {len(results)}."
        )

    return results


# =====================================================
# SINGLE ARTICLE FALLBACK
# =====================================================

def score_single_article(article, index):
    """Score one article independently if batch scoring fails."""

    print(
        f"Retrying article {index + 1} individually...",
        flush=True
    )

    results = call_scoring_model([article])

    if len(results) != 1:
        raise ValueError(
            "Individual scoring returned an invalid count."
        )

    return validate_score(results[0], index)


# =====================================================
# BATCH SCORING ENGINE
# =====================================================

def score_articles_batch(articles):
    """
    Score multiple news articles using local Qwen.

    Returns one validated score dictionary per article,
    preserving the original input order.
    """

    if not articles:
        return []

    article_count = len(articles)

    print(
        f"\nStarting Qwen scoring for {article_count} articles...",
        flush=True
    )

    validated_results = []

    try:
        raw_results = call_scoring_model(articles)

        for index, result in enumerate(raw_results):

            scores = validate_score(result, index)

            validated_results.append(scores)

            print(
                f"Article {index + 1}: "
                f"{scores['importance_score']}/100",
                flush=True
            )

    except Exception as batch_error:

        print(
            f"Batch scoring failed: "
            f"{type(batch_error).__name__}: {batch_error}",
            flush=True
        )

        print(
            "Switching to individual article scoring...",
            flush=True
        )

        validated_results = []

        for index, article in enumerate(articles):

            try:
                scores = score_single_article(
                    article,
                    index
                )

                validated_results.append(scores)

                print(
                    f"Article {index + 1}: "
                    f"{scores['importance_score']}/100",
                    flush=True
                )

            except Exception as error:

                print(
                    f"Article {index + 1} failed: "
                    f"{type(error).__name__}: {error}",
                    flush=True
                )

                raise RuntimeError(
                    f"Scoring failed for article {index + 1}: "
                    f"{type(error).__name__}: {error}"
                ) from error

    print(
        f"Successfully scored {len(validated_results)} articles.",
        flush=True
    )

    return validated_results