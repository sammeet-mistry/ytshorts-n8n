
import json
import re
from datetime import date, time
from time import perf_counter
from typing import Any

from app.ai.service import client
from app.config import settings


# =====================================================
# CONSTANTS
# =====================================================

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

EXTRACTION_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "state": {"type": ["string", "null"], "enum": INDIAN_STATES + [None]},
        "city": {"type": ["string", "null"]},
        "district": {"type": ["string", "null"]},
        "event_date": {"type": ["string", "null"]},
        "event_time": {"type": ["string", "null"]},
        "event_timezone": {"type": ["string", "null"]},
        "event_date_evidence": {"type": ["string", "null"]},
        "event_time_evidence": {"type": ["string", "null"]},
        "category": {"type": "string", "enum": CATEGORIES},
        "event_description": {"type": "string"},
        "location_reason": {"type": "string"},
        "extraction_confidence": {
            "type": "number",
            "minimum": 0,
            "maximum": 1
        }
    },
    "required": [
        "state", "city", "district", "event_date", "event_time",
        "event_timezone", "event_date_evidence", "event_time_evidence",
        "category", "event_description", "location_reason",
        "extraction_confidence"
    ],
    "additionalProperties": False
}

EXTRACTION_BATCH_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "results": {
            "type": "array",
            "items": EXTRACTION_JSON_SCHEMA
        }
    },
    "required": ["results"],
    "additionalProperties": False
}


CATEGORY_KEYWORDS = {
    "Government/Policy": [
        "government", "govt", "minister", "ministry", "policy",
        "cabinet", "committee", "scheme", "ordinance", "department",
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
        "mine collapse", "fire", "heavy rain", "heatwave",
        "storm", "disaster",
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


# =====================================================
# TEXT UTILITIES
# =====================================================

def normalize_text(value: Any) -> str:
    if value is None:
        return ""

    text = str(value).lower()
    text = text.replace("_", " ").replace("/", " ")
    text = re.sub(r"[^a-z0-9.\-\s]", " ", text)
    text = re.sub(r"\s+", " ", text)

    return text.strip()


def clean_optional_text(value: Any):
    if not isinstance(value, str):
        return None

    value = value.strip()

    return value or None


def extract_json(content: str | None) -> dict:
    """
    Parse one JSON object from an Ollama response.

    Ollama's JSON mode normally returns clean JSON, but some model builds
    may still include fences, a short preamble, or trailing text. Use the
    JSON decoder to find a complete object rather than a greedy regex.
    """
    if not isinstance(content, str) or not content.strip():
        raise ValueError("The AI model returned an empty response.")

    cleaned = content.strip()
    cleaned = re.sub(r"<think>.*?</think>", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"^\s*```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```\s*$", "", cleaned)

    try:
        result = json.loads(cleaned)
        if isinstance(result, dict):
            return result
    except json.JSONDecodeError:
        pass

    decoder = json.JSONDecoder()
    for match in re.finditer(r"\{", cleaned):
        try:
            result, _ = decoder.raw_decode(cleaned[match.start():])
        except json.JSONDecodeError:
            continue
        if isinstance(result, dict):
            return result

    raise ValueError(
        "Could not parse a complete JSON object from the AI response. "
        f"Response preview: {cleaned[:300]!r}"
    )


def has_valid_extraction_confidence(result: Any) -> bool:
    """Return True only for a real numeric confidence in the 0..1 range."""
    if not isinstance(result, dict):
        return False

    confidence = result.get("extraction_confidence")
    return (
        isinstance(confidence, (int, float))
        and not isinstance(confidence, bool)
        and 0 <= confidence <= 1
    )


# =====================================================
# STATE DETECTION
# =====================================================

def detect_state_from_text(text: str):
    normalized = normalize_text(text)

    aliases = []

    for state, state_aliases in STATE_ALIASES.items():
        for alias in state_aliases:
            aliases.append((state, alias))

    aliases.sort(
        key=lambda item: len(item[1]),
        reverse=True,
    )

    for state, alias in aliases:

        pattern = (
            r"(?<![a-z])"
            + re.escape(alias)
            + r"(?![a-z])"
        )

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


# =====================================================
# CATEGORY DETECTION
# =====================================================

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

    # Prioritise major physical incidents.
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


# =====================================================
# DATE AND TIME VALIDATION
# =====================================================

def validate_event_date(value: Any):

    if not isinstance(value, str):
        return None

    value = value.strip()

    if not value:
        return None

    try:
        return date.fromisoformat(value).isoformat()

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

        if parsed.tzinfo is not None:
            return None

        return parsed.strftime("%H:%M:%S")

    except ValueError:
        return None


# =====================================================
# EXTRACTION VALIDATION
# =====================================================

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

    city = clean_optional_text(
        result.get("city")
    )

    district = clean_optional_text(
        result.get("district")
    )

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
            location_reason = "State identified in article title."

        elif state_method == "summary_rule":
            location_reason = "State identified in article summary."

        elif state_method == "url_rule":
            location_reason = "State identified in article URL."

        elif state:
            location_reason = "State identified by AI extraction."

        else:
            location_reason = "State could not be identified confidently."

    confidence = result.get(
        "extraction_confidence",
        0,
    )

    try:
        confidence = float(confidence)

    except (TypeError, ValueError):
        confidence = 0.0

    confidence = max(
        0.0,
        min(confidence, 1.0),
    )

    if state and state_method != "ai":
        confidence = max(confidence, 0.80)

    if not state:
        confidence = min(confidence, 0.40)

    # Event date is optional.
    event_date = validate_event_date(
        result.get("event_date")
    )

    event_time = validate_event_time(
        result.get("event_time")
    )

    event_timezone = clean_optional_text(
        result.get("event_timezone")
    )

    if not event_time:
        event_timezone = None

    event_date_evidence = clean_optional_text(
        result.get("event_date_evidence")
    )

    event_time_evidence = clean_optional_text(
        result.get("event_time_evidence")
    )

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


# =====================================================
# AI PROMPT
# =====================================================

def build_prompt(article: dict):

    return f"""
/no_think

You are the information extraction engine for Publicnewsbrief.com.

Your job is to extract useful information from a news article
for an automated Indian news YouTube Shorts production system.

ARTICLE:

Title: {article.get("title")}
URL: {article.get("url")}
Source: {article.get("source")}
Summary: {article.get("summary")}
Published at: {article.get("published_at")}
Latest update at: {article.get("latest_update_at")}

EXTRACTION RULES:

1. Identify the Indian state connected to the event.

2. Use only India's 28 states.
   Do not return a Union Territory.

3. Identify the city and district when supported.

4. Identify the actual event date if explicitly available.
   Do not confuse publication date with event date.

5. Event date is OPTIONAL.
   If unavailable, return null.
   Do not guess.

6. Extract event time only when explicitly supported.

7. For an event in India with an explicitly reported local time,
   use Asia/Kolkata as the timezone.

8. Choose one category:

{", ".join(CATEGORIES)}

9. Write a short factual event description.

10. Explain why the identified state is relevant.

11. extraction_confidence must be between 0 and 1.

12. Do not invent facts or locations.

13. Missing information must be null.

Return ONLY valid JSON:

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


# =====================================================
# SINGLE ARTICLE EXTRACTION
# =====================================================

def call_extraction_model(article: dict) -> dict:
    """
    Extract one article with bounded retries.

    A malformed response is retried; it is never silently converted into
    an empty extraction or assigned an invented confidence score.
    """
    title = str(article.get("title") or "")[:400]
    summary = str(article.get("summary") or "")[:1200]
    source = str(article.get("source") or "")[:100]
    url = str(article.get("url") or "")[:300]

    prompt = f"""
/no_think
Extract facts from this Indian news article.
Return exactly one valid JSON object and nothing else.

Rules:
- state must be one of India's 28 states, or null. Never use a Union Territory.
- city and district only if stated or clearly supported; otherwise null.
- event_date must be YYYY-MM-DD and only if the event date is explicit.
- Do not use the publication date as the event date.
- event_time only if explicitly reported; otherwise null.
- event_timezone should be Asia/Kolkata only when an explicit Indian local time is given.
- category must be exactly one of: {", ".join(CATEGORIES)}
- Keep event_description and location_reason to one short sentence.
- extraction_confidence is a number from 0 to 1.
- Never guess. Unknown values are null.

Article title: {title}
Source: {source}
URL: {url}
Summary: {summary}

Return this exact JSON shape:
{{
  "state": null,
  "city": null,
  "district": null,
  "event_date": null,
  "event_time": null,
  "event_timezone": null,
  "event_date_evidence": null,
  "event_time_evidence": null,
  "category": "Other Significant Development",
  "event_description": "",
  "location_reason": "",
  "extraction_confidence": 0.0
}}
"""

    # Change generation settings on each retry. Repeating the exact same
    # Ollama request is unlikely to recover from a token-repeat abort.
    retry_options = [
        {
            "temperature": 0,
            "top_p": 0.7,
            "top_k": 20,
            "repeat_penalty": 1.25,
            "num_ctx": 3072,
            "num_predict": 256,
        },
        {
            "temperature": 0.1,
            "top_p": 0.8,
            "top_k": 30,
            "repeat_penalty": 1.35,
            "repeat_last_n": 128,
            "num_ctx": 3072,
            "num_predict": 192,
        },
        {
            "temperature": 0.2,
            "top_p": 0.85,
            "top_k": 40,
            "repeat_penalty": 1.4,
            "repeat_last_n": 128,
            "num_ctx": 3072,
            "num_predict": 160,
        },
    ]

    last_error = None
    for attempt, options in enumerate(retry_options, start=1):
        try:
            response = client.chat(
                model=settings.OLLAMA_MODEL,
                think=False,
                format=EXTRACTION_JSON_SCHEMA,
                options=options,
                messages=[{"role": "user", "content": prompt}],
            )
            raw_content = response.message.content
            result = extract_json(raw_content)
            if not has_valid_extraction_confidence(result):
                raise ValueError(
                    "The AI response has no numeric extraction_confidence "
                    "between 0 and 1. "
                    f"Response preview: {str(raw_content)[:500]!r}"
                )
            return result
        except Exception as error:
            last_error = error
            print(
                f"Extraction attempt {attempt}/3 failed for "
                f"{title or 'untitled article'} "
                f"(num_predict={options['num_predict']}, "
                f"temperature={options['temperature']}): {error}",
                flush=True,
            )

    raise RuntimeError(
        f"Extraction failed after 3 attempts for "
        f"{title or 'untitled article'}: {last_error}"
    ) from last_error


# =====================================================
# ARTICLE EXTRACTION
# =====================================================

def extract_article_batch(articles: list[dict]) -> list[dict]:
    """Extract a small batch in one constrained model call, then retry only bad rows."""
    if not articles:
        return []

    # Keep the prompt compact. These are the only source fields the model needs.
    compact_articles = [
        {
            "title": str(article.get("title") or "")[:400],
            "source": str(article.get("source") or "")[:100],
            "summary": str(article.get("summary") or "")[:1200],
            "url": str(article.get("url") or "")[:300],
            "published_at": str(article.get("published_at") or "")[:40],
            "latest_update_at": str(article.get("latest_update_at") or "")[:40],
        }
        for article in articles
    ]

    batch_prompt = f"""
/no_think
Extract the supplied Indian news articles. Return one result per input article,
in the same order. Do not merge stories or omit articles.

Rules:
- state: one of India's 28 states, or null. Never return a Union Territory.
- city/district only when supported by the article; otherwise null.
- event_date only when the event date is explicit (YYYY-MM-DD); never substitute publication date.
- event_time and timezone only when explicitly reported. Indian local time uses Asia/Kolkata.
- category must match the schema.
- event_description and location_reason: one concise factual sentence each.
- confidence must reflect evidence; never guess. Unknown values are null.

ARTICLES:
{json.dumps(compact_articles, ensure_ascii=False, default=str)}
"""

    raw_results = []
    started = perf_counter()
    try:
        response = client.chat(
            model=settings.OLLAMA_MODEL,
            think=False,
            format=EXTRACTION_BATCH_JSON_SCHEMA,
            options={
                "temperature": 0,
                "top_p": 0.8,
                "repeat_penalty": 1.2,
                "num_ctx": 4096,
                # Three compact results should fit comfortably; schema bounds output.
                "num_predict": min(1024, max(384, len(articles) * 256)),
            },
            messages=[{"role": "user", "content": batch_prompt}],
        )
        batch_data = extract_json(response.message.content)
        results = batch_data.get("results", [])
        if isinstance(results, list):
            # Preserve valid positional results. Missing/invalid rows alone
            # are retried below; extra model rows are ignored.
            raw_results = results[:len(articles)]
        else:
            raise ValueError("Batch response did not contain a results array.")
    except Exception as error:
        print(f"Batch extraction failed; using individual fallback: {error}", flush=True)
        raw_results = []

    batch_elapsed = perf_counter() - started
    print(
        f"Extraction batch: {len(articles)} article(s), "
        f"{len(raw_results)} result(s), {batch_elapsed:.2f}s",
        flush=True,
    )

    final_results = []
    for index, article in enumerate(articles):
        raw_result = raw_results[index] if index < len(raw_results) else None

        if not has_valid_extraction_confidence(raw_result):
            retry_started = perf_counter()
            print(
                f"Extraction row {index + 1}/{len(articles)} invalid or missing; "
                "retrying this article individually.",
                flush=True,
            )
            raw_result = call_extraction_model(article)
            print(
                f"Individual fallback {index + 1} completed in "
                f"{perf_counter() - retry_started:.2f}s",
                flush=True,
            )

        if not has_valid_extraction_confidence(raw_result):
            raise ValueError(
                f"Extraction result {index + 1} has no valid "
                "extraction_confidence between 0 and 1."
            )

        final_results.append(validate_extraction(raw_result, article))

    return final_results
