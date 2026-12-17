
import json
import re
from datetime import date, time
from typing import Any

from app.ai.service import client
from app.config import settings


INDIAN_STATES = [
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar",
    "Chhattisgarh", "Goa", "Gujarat", "Haryana", "Himachal Pradesh",
    "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh",
    "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland",
    "Odisha", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu",
    "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand",
    "West Bengal",
]

CATEGORIES = [
    "Government/Policy",
    "Infrastructure/Transport",
    "Crime/Public Safety",
    "Disaster/Weather",
    "Environment/Climate",
    "Defence/Security",
    "Major Court Decision",
    "Business/Economy",
    "Technology/Innovation",
    "Other Significant Development",
]

STATE_ALIASES = {
    "Andhra Pradesh": ["andhra pradesh", "andhra"],
    "Arunachal Pradesh": ["arunachal pradesh", "arunachal"],
    "Assam": ["assam"],
    "Bihar": ["bihar"],
    "Chhattisgarh": ["chhattisgarh", "chattisgarh"],
    "Goa": ["goa"],
    "Gujarat": ["gujarat"],
    "Haryana": ["haryana"],
    "Himachal Pradesh": ["himachal pradesh", "himachal"],
    "Jharkhand": ["jharkhand"],
    "Karnataka": ["karnataka"],
    "Kerala": ["kerala", "keralam"],
    "Madhya Pradesh": ["madhya pradesh"],
    "Maharashtra": ["maharashtra"],
    "Manipur": ["manipur"],
    "Meghalaya": ["meghalaya"],
    "Mizoram": ["mizoram"],
    "Nagaland": ["nagaland"],
    "Odisha": ["odisha", "orissa"],
    "Punjab": ["punjab"],
    "Rajasthan": ["rajasthan"],
    "Sikkim": ["sikkim"],
    "Tamil Nadu": ["tamil nadu", "tamilnadu", "t.n."],
    "Telangana": ["telangana"],
    "Tripura": ["tripura"],
    "Uttar Pradesh": ["uttar pradesh"],
    "Uttarakhand": ["uttarakhand", "uttaranchal"],
    "West Bengal": ["west bengal", "west-bengal"],
}

CATEGORY_KEYWORDS = {
    "Government/Policy": [
        "government", "govt", "minister", "ministry", "policy",
        "cabinet", "panel", "committee", "scheme", "ordinance",
        "department", "school uniform", "education department",
    ],
    "Infrastructure/Transport": [
        "metro", "railway", "train", "highway", "road project",
        "airport", "bridge", "infrastructure", "expressway",
        "transport", "flyover",
    ],
    "Crime/Public Safety": [
        "murder", "arrested", "arrest", "police", "theft",
        "fraud", "rape", "accused", "investigation", "crime",
    ],
    "Disaster/Weather": [
        "earthquake", "flood", "cyclone", "landslide", "explosion",
        "mine collapse", "mine blast", "fire", "heavy rain",
        "heatwave", "storm", "disaster",
    ],
    "Environment/Climate": [
        "pollution", "climate", "forest", "wildlife", "conservation",
        "emissions", "environment", "air quality",
    ],
    "Defence/Security": [
        "army", "navy", "air force", "defence", "military",
        "border security", "missile",
    ],
    "Major Court Decision": [
        "supreme court", "high court", "court ruling", "judgment",
        "judgement", "verdict", "court order",
    ],
    "Business/Economy": [
        "company", "business", "industry", "economy", "investment",
        "stock market", "startup", "trade", "manufacturing",
    ],
    "Technology/Innovation": [
        "artificial intelligence", "technology", "tech",
        "innovation", "semiconductor", "digital", "robotics",
    ],
}


def normalize_text(value: Any) -> str:
    if value is None:
        return ""

    text = str(value).lower()
    text = text.replace("_", " ").replace("/", " ")
    text = re.sub(r"[^a-z0-9.\-\s]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def extract_json(content: str | None) -> dict:
    if not content or not content.strip():
        raise ValueError("The AI model returned an empty response.")

    cleaned = content.strip()
    cleaned = re.sub(
        r"^```(?:json)?\s*|\s*```$",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )

    try:
        result = json.loads(cleaned)
        if isinstance(result, dict):
            return result
    except json.JSONDecodeError:
        pass

    match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
    if match:
        result = json.loads(match.group(0))
        if isinstance(result, dict):
            return result

    raise ValueError("Could not parse valid JSON from the AI response.")


def detect_state_from_text(text: str):
    normalized = normalize_text(text)
    aliases = []

    for state, state_aliases in STATE_ALIASES.items():
        for alias in state_aliases:
            aliases.append((state, alias))

    aliases.sort(key=lambda item: len(item[1]), reverse=True)

    for state, alias in aliases:
        pattern = r"(?<![a-z])" + re.escape(alias) + r"(?![a-z])"
        if re.search(pattern, normalized):
            return state

    return None


def detect_state(article: dict, ai_state: Any = None):
    title = article.get("title", "") or ""
    summary = article.get("summary", "") or ""
    url = article.get("url", "") or ""

    state = detect_state_from_text(title)
    if state:
        return state, "title_rule"

    state = detect_state_from_text(summary)
    if state:
        return state, "summary_rule"

    state = detect_state_from_text(url)
    if state:
        return state, "url_rule"

    if isinstance(ai_state, str):
        for valid_state in INDIAN_STATES:
            if ai_state.strip().lower() == valid_state.lower():
                return valid_state, "ai"

    return None, "not_found"


def detect_category(article: dict, ai_category: Any = None):
    if isinstance(ai_category, str):
        for category in CATEGORIES:
            if ai_category.strip().lower() == category.lower():
                return category, "ai"

    combined_text = normalize_text(
        " ".join([
            str(article.get("title") or ""),
            str(article.get("summary") or ""),
        ])
    )

    # Physical incidents take priority over administrative responses
    # or arrests mentioned in the same article.
    for keyword in CATEGORY_KEYWORDS["Disaster/Weather"]:
        if keyword in combined_text:
            return "Disaster/Weather", "keyword_rule"

    for category, keywords in CATEGORY_KEYWORDS.items():
        if category == "Disaster/Weather":
            continue

        for keyword in keywords:
            if keyword in combined_text:
                return category, "keyword_rule"

    return "Other Significant Development", "default"


def clean_optional_text(value: Any):
    if not isinstance(value, str):
        return None

    value = value.strip()
    return value or None


def validate_event_date(value: Any):
    if not isinstance(value, str):
        return None

    value = value.strip()
    if not value:
        return None

    try:
        parsed = date.fromisoformat(value)
        return parsed.isoformat()
    except ValueError:
        return None


def validate_event_time(value: Any):
    if not isinstance(value, str):
        return None

    value = value.strip()
    if not value:
        return None

    try:
        parsed = time.fromisoformat(value)

        # Store local clock time only. Timezone is stored separately.
        if parsed.tzinfo is not None:
            return None

        return parsed.strftime("%H:%M:%S")
    except ValueError:
        return None


def validate_extraction(result: Any, article: dict):
    if not isinstance(result, dict):
        result = {}

    state, state_method = detect_state(
        article,
        result.get("state"),
    )

    category, category_method = detect_category(
        article,
        result.get("category"),
    )

    city = clean_optional_text(result.get("city"))
    district = clean_optional_text(result.get("district"))

    event_description = clean_optional_text(
        result.get("event_description")
    )

    if not event_description:
        event_description = clean_optional_text(
            article.get("title")
        )

    location_reason = clean_optional_text(
        result.get("location_reason")
    )

    if not location_reason:
        if state_method == "title_rule":
            location_reason = (
                "The article title explicitly identifies the state."
            )
        elif state_method == "url_rule":
            location_reason = "The article URL identifies the state."
        elif state_method == "summary_rule":
            location_reason = "The article summary identifies the state."
        elif state:
            location_reason = "The AI extraction identified the state."
        else:
            location_reason = (
                "The state could not be confidently identified."
            )

    confidence = result.get("extraction_confidence", 0)

    try:
        confidence = float(confidence)
    except (TypeError, ValueError):
        confidence = 0.0

    confidence = max(0.0, min(confidence, 1.0))

    if state and state_method != "ai":
        confidence = max(confidence, 0.80)
        confidence = min(confidence, 0.90)

    if not state:
        confidence = min(confidence, 0.40)

    event_date = validate_event_date(result.get("event_date"))
    event_time = validate_event_time(result.get("event_time"))

    event_timezone = clean_optional_text(
        result.get("event_timezone")
    )

    # Only accept a timezone when a time was actually extracted.
    if not event_time:
        event_timezone = None

    event_date_evidence = clean_optional_text(
        result.get("event_date_evidence")
    )
    event_time_evidence = clean_optional_text(
        result.get("event_time_evidence")
    )

    # Evidence must accompany the corresponding extracted value.
    if not event_date:
        event_date_evidence = None

    if not event_time:
        event_time_evidence = None

    return {
        "state": state,
        "city": city,
        "district": district,
        "event_date": event_date,
        "event_time": event_time,
        "event_timezone": event_timezone,
        "event_date_evidence": event_date_evidence,
        "event_time_evidence": event_time_evidence,
        "category": category,
        "event_description": event_description,
        "location_reason": location_reason,
        "extraction_confidence": round(confidence, 2),
        "state_detection_method": state_method,
        "category_detection_method": category_method,
    }


def build_prompt(article: dict) -> str:
    return f"""
/no_think

You are an Indian news information extraction system.

Extract information only from the supplied article metadata.
Do not invent locations, dates, times, or facts.

ARTICLE:
Title: {article.get("title")}
URL: {article.get("url")}
Source: {article.get("source")}
Summary: {article.get("summary")}
Published at: {article.get("published_at")}
Latest update at: {article.get("latest_update_at")}

RULES:
1. Identify the Indian state directly connected to the event.
2. Use one of India's 28 states. Do not return a Union Territory.
3. City and district must be null unless explicitly supported.
4. event_date means the date the event happened, not the article
   publication date. Use YYYY-MM-DD. If unknown, return null.
5. event_time means the actual local clock time of the event.
   Use 24-hour HH:MM:SS format. If not explicitly reported, null.
6. event_timezone must be explicitly supported. For a clearly
   identified Indian local event time, use Asia/Kolkata.
   Otherwise return null.
7. event_date_evidence must quote or closely identify the supplied
   text supporting the event date. If no date, return null.
8. event_time_evidence must quote or closely identify the supplied
   text supporting the event time. If no time, return null.
9. Never convert publication time into event time.
10. Select one category from this list:
    {", ".join(CATEGORIES)}
11. event_description must be a concise factual description.
12. location_reason must explain the evidence for the state.
13. extraction_confidence must be between 0 and 1.
14. Do not guess. Missing information must be null.

Return ONLY this JSON object:
{{
  "state": null,
  "city": null,
  "district": null,
  "event_date": null,
  "event_time": null,
  "event_timezone": null,
  "event_date_evidence": null,
  "event_time_evidence": null,
  "category": null,
  "event_description": "",
  "location_reason": "",
  "extraction_confidence": 0.0
}}
"""


def call_extraction_model(article: dict) -> dict:
    prompt = build_prompt(article)

    response = client.chat(
        model=settings.OLLAMA_MODEL,
        think=False,
        format="json",
        options={
            "temperature": 0,
            "top_p": 0.8,
            "repeat_penalty": 1.15,
            "num_ctx": 4096,
            "num_predict": 1024,
        },
        messages=[
            {
                "role": "user",
                "content": prompt,
            }
        ],
    )

    content = response.message.content
    return extract_json(content)


def extract_article_batch(articles: list[dict]) -> list[dict]:
    if not articles:
        return []

    raw_results = []

    try:
        batch_prompt = (
            "/no_think\n"
            "Extract each article separately. Return JSON with a "
            "'results' array containing exactly one object per article.\n"
            "Use the same fields and rules as the individual extraction "
            "prompt. For every article, do not guess missing dates or times.\n"
            + json.dumps(articles, ensure_ascii=False, default=str)
        )

        response = client.chat(
            model=settings.OLLAMA_MODEL,
            think=False,
            format="json",
            options={
                "temperature": 0,
                "top_p": 0.8,
                "repeat_penalty": 1.15,
                "num_ctx": 4096,
                "num_predict": 2048,
            },
            messages=[
                {
                    "role": "user",
                    "content": batch_prompt,
                }
            ],
        )

        content = response.message.content
        batch_data = extract_json(content)
        results = batch_data.get("results", [])

        if isinstance(results, list) and len(results) == len(articles):
            raw_results = results

    except Exception:
        raw_results = []

    # Fall back to one article at a time if the batch response
    # is invalid or does not contain exactly the expected count.
    if len(raw_results) != len(articles):
        raw_results = []

        for article in articles:
            try:
                raw_results.append(call_extraction_model(article))
            except Exception as error:
                print(
                    "Individual extraction failed for "
                    f"{article.get('title', 'unknown article')}: {error}"
                )
                raw_results.append({})

    final_results = []

    for index, article in enumerate(articles):
        raw_result = (
            raw_results[index]
            if index < len(raw_results)
            else {}
        )

        final_results.append(
            validate_extraction(raw_result, article)
        )

    return final_results
