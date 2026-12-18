
import json
import re

from app.ai.service import client
from app.config import settings


# =====================================================
# ANALYSIS DIMENSIONS
# These are analytical signals, NOT final article scores.
# =====================================================

SCORE_LIMITS = {
    "public_impact_score": 25,
    "significance_score": 20,
    "recency_score": 20,
    "source_reliability_score": 20,
    "audience_interest_score": 15,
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
Use the supplied publication and update timestamps.
Do not confuse the event date with the publication date.
Old events republished without meaningful updates should not
receive high recency assessments.

SOURCE RELIABILITY — 0 TO 20
Assess the credibility of the supplied publication or source.
Do not assume independent corroboration unless supplied.

AUDIENCE INTEREST — 0 TO 15
Assess the likely public relevance, urgency and interest
of the actual development.

IMPORTANT:
These five values are analytical signals only.
Do not calculate a final importance score.
Do not rank articles against one another in this stage.
Do not automatically reward dramatic headlines.
Do not invent facts, statistics, locations or sources.
If information is insufficient, assess conservatively.
"""


# =====================================================
# JSON EXTRACTION
# =====================================================

def extract_json(content):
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

    match = re.search(r"\{.*\}", content, re.DOTALL)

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

Your job is to analyse the actual news developments supplied
to you. This is the FIRST stage of a two-stage process.

Analyse exactly {article_count} articles.

The system will later compare the complete analysed news pool
and assign relative marks. You must NOT assign final rankings
or final importance scores now.

ANALYSIS DIMENSIONS:

{SCORING_GUIDELINES}

RULES:

1. Analyse the actual event, not just its headline.
2. Distinguish routine updates from genuinely important events.
3. Consider public impact and geographical significance.
4. Consider the supplied publication and update timestamps.
5. Evaluate source reliability separately.
6. Do not assume facts that are not supplied.
7. Do not invent corroboration.
8. Do not rank articles against each other in this stage.
9. Do not calculate a final total.
10. Return exactly one analysis result per article.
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
# QWEN ANALYSIS REQUEST
# =====================================================

def call_analysis_model(articles):
    prompt = build_analysis_prompt(articles)

    try:
        response = client.chat(
            model=settings.OLLAMA_MODEL,
            think=False,
            format="json",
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
        raise ValueError("Qwen response must be a JSON object.")

    results = data.get("results")

    if not isinstance(results, list):
        raise ValueError("Qwen response has no valid results list.")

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
# RELATIVE MARKING
# =====================================================

def calculate_relative_scores(articles):
    """
    Calculate final scores by comparing every analysed article
    in the complete pool.

    First calculate an analytical priority index.
    Then convert each article's position into a percentile score.

    Highest-ranked article: 100
    Lowest-ranked article: 0
    Tied articles: same average-rank score
    Single article: 100
    """

    if not articles:
        return []

    required_fields = list(SCORE_LIMITS.keys())

    for article in articles:
        for field in required_fields:
            if getattr(article, field, None) is None:
                raise ValueError(
                    f"Article {article.id} has not been fully analysed. "
                    f"Missing {field}."
                )

    # The analytical dimensions retain their original weights.
    # This index is only used to establish relative ordering.
    def priority_index(article):
        return sum(
            getattr(article, field)
            for field in required_fields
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

    # Equal analytical totals receive equal relative marks.
    index = 0

    while index < total:
        current_value = priority_index(ranked[index])

        tie_end = index

        while (
            tie_end + 1 < total
            and priority_index(ranked[tie_end + 1]) == current_value
        ):
            tie_end += 1

        # Average rank of all tied articles.
        average_rank = (index + tie_end) / 2

        relative_score = round(
            100 * (total - 1 - average_rank) / (total - 1)
        )

        for tied_index in range(index, tie_end + 1):
            ranked[tied_index].importance_score = relative_score

        index = tie_end + 1

    return ranked


# =====================================================
# BACKWARD-COMPATIBILITY ALIAS
# =====================================================

def score_articles_batch(articles):
    """
    Keep the old function name available for any existing
    code that imports it.

    It now performs analysis only. Relative scoring must be
    performed after the complete article pool is analysed.
    """

    return analyze_articles_batch(articles)
