import json
import re

from app.ai.service import client
from app.config import settings


REGIONS = [
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh",
    "Goa", "Gujarat", "Haryana", "Himachal Pradesh", "Jharkhand", "Karnataka",
    "Kerala", "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya",
    "Mizoram", "Nagaland", "Odisha", "Punjab", "Rajasthan", "Sikkim",
    "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand",
    "West Bengal", "Andaman and Nicobar Islands", "Chandigarh",
    "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Jammu and Kashmir",
    "Ladakh", "Lakshadweep", "Puducherry",
]

CATEGORIES = [
    "Government/Policy", "Infrastructure/Transport", "Crime/Public Safety",
    "Disaster/Weather", "Environment/Climate", "Defence/Security",
    "Major Court Decision", "Business/Economy", "Technology/Innovation",
    "Education", "Healthcare", "Sports", "Entertainment", "Science",
    "Other Significant Development",
]


def classify_article(article):
    article_text = str(article.get("article_text") or "").strip()
    article_text_status = str(article.get("article_text_status") or "not_available")

    prompt = f"""
/no_think
Classify this Indian news article. Return JSON only.

Read the ARTICLE BODY when available. Use the title and RSS summary as supporting
context, not as a replacement for the article body.
Identify every Indian state or Union Territory where the reported event happens
or where a concrete, direct effect is felt.
A state can be included only when the article provides evidence that the event
happens there or directly affects it. Do not include places that are only
mentioned in passing, used for comparison, or named as a publisher location.
Do not infer a state from the publisher's headquarters. Do not guess.

For multi-state events, include every directly affected state in regions and set
region_scope to multi_state. For a genuinely nationwide development, use
region_scope national and set national_impact true only when it has a concrete
direct effect across India. Otherwise use local, state, or unknown as appropriate.

regions must contain only these exact names:
{", ".join(REGIONS)}

region_scope: local, state, multi_state, national, or unknown.
category must be one of:
{", ".join(CATEGORIES)}

TITLE:
{str(article.get("title") or "")[:500]}

PUBLISHER:
{str(article.get("source") or "")[:100]}

RSS SUMMARY:
{str(article.get("summary") or "")[:1800]}

ARTICLE BODY EXTRACTION STATUS:
{article_text_status}

ARTICLE BODY:
{article_text if article_text else "Not available. Classify cautiously using the title and RSS summary only."}

Return this JSON structure:
{{"regions":[],"region_scope":"unknown","national_impact":false,"category":"Other Significant Development","confidence":0.0,"reason":""}}
"""

    response = client.chat(
        model=settings.OLLAMA_MODEL,
        think=False,
        format="json",
        options={
            "temperature": 0,
            "top_p": 0.7,
            "repeat_penalty": 1.2,
            "num_ctx": 4096,
            "num_predict": 256,
        },
        messages=[{"role": "user", "content": prompt}],
    )

    content = response.message.content or ""
    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", content, re.S)
        if not match:
            raise ValueError("Classification model returned invalid JSON.")
        data = json.loads(match.group(0))

    if not isinstance(data, dict):
        raise ValueError("Classification response must be an object.")

    regions = data.get("regions") if isinstance(data.get("regions"), list) else []
    canonical = {name.lower(): name for name in REGIONS}
    regions = list(
        dict.fromkeys(
            canonical[item.strip().lower()]
            for item in regions
            if isinstance(item, str) and item.strip().lower() in canonical
        )
    )

    scope = data.get("region_scope")
    if scope not in {"local", "state", "multi_state", "national", "unknown"}:
        scope = "unknown"

    category = data.get("category")
    if category not in CATEGORIES:
        category = "Other Significant Development"

    try:
        confidence = max(0.0, min(1.0, float(data.get("confidence", 0))))
    except (TypeError, ValueError):
        confidence = 0.0

    # A multi-state result must retain every validated region. The singular
    # state column is populated only when there is exactly one region.
    if len(regions) > 1:
        scope = "multi_state"

    reason = str(data.get("reason") or "")[:1000]
    if article_text_status != "fetched":
        reason = (
            f"{reason} Article body unavailable ({article_text_status}); "
            "classification used RSS information only."
        ).strip()

    return {
        "regions": regions,
        "state": regions[0] if len(regions) == 1 else None,
        "geo_scope": scope,
        "national_impact": data.get("national_impact") is True,
        "category": category,
        "confidence": confidence,
        "reason": reason,
    }
