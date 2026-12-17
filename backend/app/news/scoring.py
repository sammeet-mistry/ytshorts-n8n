
import json

from app.ai.service import client


SCORE_LIMITS = {
    "public_impact_score": 25,
    "significance_score": 20,
    "recency_score": 20,
    "source_reliability_score": 20,
    "audience_interest_score": 15
}


def score_article(article):
    prompt = f"""
You are an editorial scoring assistant for India in 5 Stories.

Evaluate this candidate news article using the exact rubric.

ARTICLE:
Title: {article.get("title")}
Source: {article.get("source")}
Summary: {article.get("summary")}
Published: {article.get("published_at")}
Latest update: {article.get("latest_update_at")}

SCORING RUBRIC:
1. Public impact: 0-25
2. National/state significance: 0-20
3. Recency: 0-20
4. Source reliability: 0-20
5. Audience interest: 0-15

RULES:
- Do not invent facts or corroborating sources.
- Assess only information supplied.
- A single article is not independent corroboration.
- If source verification is unavailable, score reliability conservatively.
- Do not reward an old event merely because its article was republished.
- Explain uncertainty in the reason.
- Return JSON only.

EXPECTED JSON:
{{
  "public_impact_score": 0,
  "significance_score": 0,
  "recency_score": 0,
  "source_reliability_score": 0,
  "audience_interest_score": 0,
  "scoring_reason": "Short explanation"
}}
"""

    response = client.chat(
        model="qwen3:4b",
        format="json",
        messages=[
            {"role": "user", "content": prompt}
        ]
    )

    result = json.loads(response.message.content)

    scores = {}

    for field, maximum in SCORE_LIMITS.items():
        value = result.get(field, 0)

        if isinstance(value, bool) or not isinstance(value, (int, float)):
            value = 0

        scores[field] = max(0, min(maximum, round(value)))

    scores["importance_score"] = sum(scores.values())
    scores["scoring_reason"] = str(
        result.get("scoring_reason", "")
    )

    return scores
