import json
import re
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_database
from app.news.models import Episode, EpisodeStory, StoryScript
from app.ai.service import generate_response


router = APIRouter(prefix="/scripts", tags=["Script Studio"])

INDIAN_STATES = {
    "andhra pradesh", "arunachal pradesh", "assam", "bihar",
    "chhattisgarh", "goa", "gujarat", "haryana", "himachal pradesh",
    "jharkhand", "karnataka", "kerala", "madhya pradesh", "maharashtra",
    "manipur", "meghalaya", "mizoram", "nagaland", "odisha", "punjab",
    "rajasthan", "sikkim", "tamil nadu", "telangana", "tripura",
    "uttar pradesh", "uttarakhand", "west bengal",
}
STATE_ALIASES = {"orissa": "odisha", "uttaranchal": "uttarakhand"}
MEANINGFUL_UPDATES = {"true", "yes", "meaningful", "significant", "updated", "confirmed"}
SCRIPT_SCHEMA = {
    "type": "object",
    "properties": {
        "headline": {"type": "string", "maxLength": 100},
        "location": {"type": "string", "maxLength": 120},
        "voiceover": {"type": "string", "maxLength": 900},
        "voice_direction": {"type": "string", "maxLength": 100},
        "visual_plan": {
            "type": "array",
            "minItems": 3,
            "maxItems": 3,
            "items": {
                "type": "object",
                "properties": {
                    "time": {"type": "string"},
                    "visual": {"type": "string", "maxLength": 180},
                    "on_screen_text": {"type": "string", "maxLength": 70},
                },
                "required": ["time", "visual", "on_screen_text"],
            },
        },
        "editor_flag": {"type": "string", "maxLength": 160},
    },
    "required": [
        "headline", "location", "voiceover", "voice_direction",
        "visual_plan", "editor_flag",
    ],
}


class ScriptUpdate(BaseModel):
    script_text: str = Field(min_length=20, max_length=2000)


class BatchScriptGenerationRequest(BaseModel):
    episode_ids: list[int] = Field(min_length=1)


def serialize(script):
    article = script.article
    return {
        "id": script.id,
        "episode_id": script.episode_id,
        "article_id": script.article_id,
        "title": article.title,
        "state": article.state,
        "city": article.city,
        "category": article.category,
        "source": article.source,
        "source_url": article.url,
        "script_text": script.script_text,
        "status": script.status,
        "saved": True,
        "updated_at": script.updated_at.isoformat() if script.updated_at else None,
    }


def normalize_state(value):
    if not value:
        return None
    state = " ".join(str(value).strip().casefold().split())
    state = STATE_ALIASES.get(state, state)
    return state if state in INDIAN_STATES else None


def resolve_article_state(article):
    """Resolve a state only for geographically state-scoped stories."""
    geo_scope = str(getattr(article, "geo_scope", "") or "").strip().casefold()
    if geo_scope in {"national", "multi_state"}:
        return None
    state = normalize_state(article.state) or normalize_state(getattr(article, "ai_state", None))
    if state:
        return state.title()

    text = " ".join([
        str(article.title or ""),
        str(article.summary or ""),
        str(article.url or ""),
        str(getattr(article, "event_description", "") or ""),
    ]).casefold()

    for candidate in sorted(INDIAN_STATES, key=len, reverse=True):
        if re.search(r"(?<![a-z])" + re.escape(candidate) + r"(?![a-z])", text):
            return candidate.title()
    return None


def normalize_datetime(value):
    if value is None:
        return None
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def editorial_eligibility(stories):
    """Fail closed before generation if the five-story episode is not publishable."""
    problems = []

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    cutoff = now - timedelta(hours=24)

    for position, item in enumerate(stories, start=1):
        article = item.article
        prefix = f"Story {position} (article {article.id})"

        # Geographic location is descriptive metadata, not a script-generation
        # eligibility requirement. National, foreign and unknown locations are allowed.
        if article.duplicate_of_id is not None:
            problems.append(f"{prefix}: article is marked as a duplicate.")

        if article.event_date and article.event_date < (now.date() - timedelta(days=1)):
            meaningful = str(article.meaningful_update or "").strip().casefold() in MEANINGFUL_UPDATES
            latest_update = normalize_datetime(article.latest_update_at)
            if not meaningful or latest_update is None or latest_update < cutoff:
                problems.append(
                    f"{prefix}: event date {article.event_date.isoformat()} is older than 24 hours without a recent confirmed meaningful update."
                )

        published = normalize_datetime(article.published_at)
        updated = normalize_datetime(article.latest_update_at)
        timestamps = [value for value in (published, updated) if value is not None]
        if not timestamps or max(timestamps) < cutoff:
            problems.append(f"{prefix}: no publication/update timestamp within the last 24 hours.")

        parsed = urlparse(article.url or "")
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            problems.append(f"{prefix}: source URL is missing or invalid.")

    return problems


def build_script_prompt(article, position, total_stories, episode_context):
    geo_scope = str(
        getattr(article, "geo_scope", "unknown") or "unknown"
    ).strip().casefold()

    scope_instruction = (
        "This is NATIONAL news. Treat India as the geographic scope; "
        "do not assign or infer a state."
        if geo_scope == "national" else
        "This is MULTI-STATE news. Keep the scope regional or national; "
        "do not force it into one state."
        if geo_scope == "multi_state" else
        "Use the confirmed state only when the event is genuinely "
        "state or local scoped."
    )

    return f"""
/no_think
Create ONE factual, broadcast-quality news segment for Publicnewsbrief.com.
This is story {position} of {total_stories} in a five-story episode.

OTHER STORIES IN THIS EPISODE (do not repeat their facts):
{episode_context}

EPISODE CAMERA LANGUAGE — IMPORTANT:
The Remotion renderer, not the AI, controls the globe camera. Do not invent
camera coordinates, zoom percentages, keyframes, or animation commands.
The renderer is responsible for the continuous transition between stories:
pull back from the previous location to a wide India view, then travel
smoothly towards this story's confirmed location.

Write visuals that support that camera behaviour:
- Beat 1 establishes this story and its confirmed geographic context.
- Beat 2 develops the event with relevant supporting visuals.
- Beat 3 gives the story a natural visual conclusion.
- Do not request a separate zoom, pan, fly-through, or map transition.
- Do not tell the renderer to zoom to an unconfirmed city or state.
- Do not use publisher location as event location.
- For national or multi-state stories, use India-wide or appropriately
  regional visuals rather than forcing a state-level destination.
- Do not add a fake pin, border, route, landmark, or precise location.
- Keep the visual style consistent across all five stories.
- The transition to the next story is handled by the renderer, not this prompt.

STRICT SCRIPT REQUIREMENTS:
- Return only compact JSON matching the supplied schema; no markdown.
- Headline: concise, factual, maximum 10 words.
- Voiceover: approximately 35-85 spoken words, as the facts require.
- Use natural professional Indian English newsreader language.
- Do not pad, repeat the headline, or invent facts.
- Use only the article information below. Do not browse.
- Attribute allegations and claims to the source.
- Never invent dates, quotes, figures, causes, outcomes or coordinates.
- {scope_instruction}
- Never substitute India, a neighbouring state, or publisher city for
  a confirmed event location.
- Keep city/district unknown if not explicitly supported.
- Voice direction must describe vocal delivery only (for example,
  "calm, authoritative Indian English newsreader"). Do not put visual
  or camera instructions in voice_direction.

VISUAL PLAN REQUIREMENTS:
Return exactly 3 visual beats. Every beat must include:
- An explicit MM:SS-MM:SS time range relative to the START of this story.
- A concrete visual description.
- Short, factual on-screen text.

TIMING:
- First range starts at 00:00.
- Ranges are contiguous, chronological and non-overlapping.
- Use variable beat lengths suited to the narration.
- Do not force equal-length beats or a fixed story duration.
- Cover the estimated narration duration at roughly 2.1-2.4 spoken
  words per second. The backend scales the visual timeline to the
  measured approved WAV duration.
- Never use episode-relative timestamps, gaps, overlaps, or single times.

VISUAL QUALITY:
- Each beat must add new visual information; do not repeat one generic
  visual three times.
- Prefer relevant maps, verified locations, documents, charts,
  contextual illustrations and genuine event-related imagery.
- Never present an illustration as authentic news footage.
- Do not display unsupported figures or claims.
- Keep on-screen text short, readable and factual.
- Do not add decorative clutter or unrelated stock imagery.

OTHER REQUIREMENTS:
- Keep every field concise; final formatted script must not exceed
  2,000 characters.
- If source facts are insufficient, keep narration concise and explain
  the limitation in editor_flag.
- Do not include source URL in JSON; backend adds the verified URL.

ARTICLE FACTS:
Title: {article.title}
Summary: {article.summary or "Not supplied"}
Event description: {article.event_description or "Not supplied"}
Geographic scope: {geo_scope}
Confirmed state: {resolve_article_state(article) or "Not applicable / unconfirmed"}
City: {article.city or "Unknown"}
District: {getattr(article, "district", None) or "Unknown"}
Event date: {getattr(article, "event_date", None) or "Unknown"}
Published: {article.published_at or "Unknown"}
Latest update: {article.latest_update_at or "Unknown"}
Publisher: {article.source or "Unknown"}
Verified source URL: {article.url or "Unknown"}
Verification status: {article.verification_status or "Unknown"}
Verification notes: {article.verification_notes or "None"}
Corroborating sources: {article.corroborating_sources or "None"}
""".strip()

def parse_and_validate_script(raw, article, position):
    if not raw or not raw.strip():
        raise RuntimeError("AI returned an empty response.")

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"AI response was not valid JSON: {error.msg}") from error

    if not isinstance(data, dict):
        raise RuntimeError("AI response must be a JSON object.")

    required = ("headline", "location", "voiceover", "voice_direction", "visual_plan", "editor_flag")
    missing = [key for key in required if not data.get(key)]
    if missing:
        raise RuntimeError("AI response is missing: " + ", ".join(missing))

    headline = str(data["headline"]).strip()
    voiceover = str(data["voiceover"]).strip()
    words = re.findall(r"\b[\w’'-]+\b", voiceover)
    if len(headline.split()) > 10:
        raise RuntimeError("Headline exceeds 10 words.")
    if len(words) < 30 or len(words) > 100:
        raise RuntimeError(f"Voiceover has {len(words)} words; use a natural, fact-led length between 30 and 100 words.")

    visuals = data["visual_plan"]
    if not isinstance(visuals, list) or len(visuals) != 3:
        raise RuntimeError("Visual plan must contain exactly 3 timestamped beats.")

    previous_end = 0
    for beat in visuals:
        timestamp = str(beat.get("time", "")).strip()
        match = re.fullmatch(
            r"(\d{1,2}):([0-5]\d)\s*[-–—]\s*(\d{1,2}):([0-5]\d)",
            timestamp,
        )
        if not match:
            raise RuntimeError(
                f"Invalid visual timestamp range: {timestamp or '(blank)'}. "
                "Use story-relative MM:SS-MM:SS, beginning at 00:00."
            )

        start_seconds = int(match.group(1)) * 60 + int(match.group(2))
        end_seconds = int(match.group(3)) * 60 + int(match.group(4))
        if start_seconds != previous_end or end_seconds <= start_seconds:
            raise RuntimeError(
                f"Visual timestamp range {timestamp} is out of order, overlapping, or leaves a gap."
            )
        if end_seconds > 90:
            raise RuntimeError("Visual plan exceeds 90 seconds; shorten the narration or simplify the visual timeline.")
        if not beat.get("visual") or not beat.get("on_screen_text"):
            raise RuntimeError("Every visual beat needs a visual and on-screen text.")

        beat["time"] = (
            f"{start_seconds // 60:02d}:{start_seconds % 60:02d}-"
            f"{end_seconds // 60:02d}:{end_seconds % 60:02d}"
        )
        previous_end = end_seconds

    if previous_end < 8:
        raise RuntimeError("Visual timeline is too short to cover a complete news segment.")

    state = resolve_article_state(article)
    geo_scope = str(getattr(article, "geo_scope", "unknown") or "unknown").strip().casefold()
    location = str(data["location"]).strip()
    if geo_scope == "national":
        location = "India · National"
    elif geo_scope == "multi_state":
        location = "Multiple states · India"
    elif state and state.casefold() not in location.casefold():
        location = f"{state}; city/district not confirmed unless stated in source."
    elif not state and not location:
        location = "Location unconfirmed"

    visual_text = "\n".join(
        f"{beat['time']} — {beat['visual']} | On-screen: {beat['on_screen_text']}"
        for beat in visuals
    )
    return (
        f"STORY {position} OF 5\n"
        f"HEADLINE: {headline}\n"
        f"LOCATION: {location}\n"
        f"GEO SCOPE: {geo_scope}\n"
        f"VOICEOVER: {voiceover}\n"
        f"VOICE DIRECTION: {str(data['voice_direction']).strip()}\n"
        f"VISUAL PLAN:\n{visual_text}\n"
        f"SOURCE: {article.source or 'Source'} | {article.url}\n"
        f"EDITOR FLAG: {str(data['editor_flag']).strip()}"
    )


@router.get("/{episode_id}")
def get_scripts(episode_id: int, db: Session = Depends(get_database)):
    episode = db.query(Episode).filter(Episode.id == episode_id).first()
    if not episode:
        raise HTTPException(status_code=404, detail="Episode not found.")
    scripts = (
        db.query(StoryScript)
        .filter(StoryScript.episode_id == episode_id)
        .order_by(StoryScript.id)
        .all()
    )
    return {
        "episode_id": episode_id,
        "episode_status": episode.status,
        "total": len(scripts),
        "scripts": [serialize(item) for item in scripts],
    }


@router.post("/generate-batch")
def generate_scripts_batch(request: BatchScriptGenerationRequest, db: Session = Depends(get_database)):
    if len(request.episode_ids) != len(set(request.episode_ids)):
        raise HTTPException(status_code=400, detail="Duplicate episode IDs are not allowed.")
    results = []
    for episode_id in request.episode_ids:
        try:
            result = generate_scripts(episode_id=episode_id, force=False, db=db)
            results.append({
                "episode_id": episode_id,
                "status": result.get("status", "success"),
                "message": result.get("message", ""),
                "generated_count": result.get("generated_count", result.get("total", 0)),
                "failed_count": result.get("failed_count", len(result.get("failures", []))),
                "failures": result.get("failures", []),
                "scripts": result.get("scripts", result.get("generated_scripts", [])),
            })
        except HTTPException as error:
            detail = error.detail
            if isinstance(detail, dict):
                message = str(detail.get("message") or "Script generation was blocked.")
                problems = detail.get("problems") or []
                failures = [
                    {
                        "position": index + 1,
                        "article_id": None,
                        "title": None,
                        "error": str(problem),
                        "stage": "editorial_preflight",
                    }
                    for index, problem in enumerate(problems)
                ]
                next_step = detail.get("next_step")
            else:
                message = str(detail)
                failures = []
                next_step = None

            results.append({
                "episode_id": episode_id,
                "status": "failed",
                "message": message,
                "generated_count": 0,
                "failed_count": len(failures),
                "failures": failures,
                "problems": detail.get("problems", []) if isinstance(detail, dict) else [],
                "next_step": next_step,
                "scripts": [],
                "http_status": error.status_code,
            })
    failed = sum(1 for item in results if item["status"] != "success")
    return {
        "status": "success" if failed == 0 else "partial",
        "message": f"Processed {len(results)} episode(s); {failed} need attention.",
        "total_episodes": len(results), "failed_episodes": failed, "results": results,
    }


@router.post("/generate/{episode_id}")
def generate_scripts(
    episode_id: int,
    force: bool = Query(default=False),
    db: Session = Depends(get_database),
):
    episode = db.query(Episode).filter(Episode.id == episode_id).first()
    if not episode:
        raise HTTPException(status_code=404, detail="Episode not found.")
    if episode.status != "ready":
        raise HTTPException(status_code=400, detail="Approve the episode before generating scripts.")

    stories = (
        db.query(EpisodeStory)
        .filter(EpisodeStory.episode_id == episode_id)
        .order_by(EpisodeStory.position)
        .all()
    )
    if len(stories) != 5:
        raise HTTPException(
            status_code=400,
            detail=f"An episode video must contain exactly 5 stories. This episode has {len(stories)}.",
        )

    editorial_problems = editorial_eligibility(stories)
    if editorial_problems:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Episode failed editorial preflight. No scripts were generated or overwritten.",
                "episode_id": episode_id,
                "problems": editorial_problems,
                "next_step": "Replace the flagged stories with fresh, verified stories that meet the source and freshness requirements, then approve the episode again.",
            },
        )

    episode_context = "\n".join(
        f"{index}. {item.article.title} | {resolve_article_state(item.article)}"
        for index, item in enumerate(stories, start=1)
    )
    generated = []
    failures = []

    for position, item in enumerate(stories, start=1):
        article = item.article
        try:
            existing = (
                db.query(StoryScript)
                .filter(
                    StoryScript.episode_id == episode_id,
                    StoryScript.article_id == article.id,
                )
                .first()
            )
            if existing and not force and existing.status in {"generated", "edited"}:
                # Existing scripts are returned only if they pass the same quality checks.
                try:
                    validate_saved_script(existing.script_text, position)
                    generated.append(serialize(existing))
                    continue
                except RuntimeError:
                    pass

            prompt = build_script_prompt(article, position, 5, episode_context)
            # One bounded model call per story. Failed stories are reported for an explicit retry,
            # avoiding a second long inference call that can stall the whole episode.
            raw = generate_response(
                prompt,
                num_predict=450,
                output_format=SCRIPT_SCHEMA,
            )
            script_text = parse_and_validate_script(raw, article, position)

            if len(script_text) > 2000:
                raise RuntimeError(
                    f"Validated script is {len(script_text)} characters; maximum is 2,000. "
                    "Shorten the visual directions and editor flag."
                )

            if existing:
                existing.script_text = script_text
                existing.status = "generated"
                script = existing
            else:
                script = StoryScript(
                    episode_id=episode_id,
                    article_id=article.id,
                    script_text=script_text,
                    status="generated",
                )
                db.add(script)

            db.commit()
            db.refresh(script)
            generated.append(serialize(script))

        except Exception as error:
            db.rollback()
            failures.append({
                "position": position,
                "article_id": article.id,
                "title": article.title,
                "error": str(error),
            })

    if failures:
        return {
            "status": "partial" if generated else "failed",
            "message": f"Saved {len(generated)} valid script(s); {len(failures)} need retry.",
            "episode_id": episode_id,
            "total_stories": 5,
            "generated_count": len(generated),
            "failed_count": len(failures),
            "generated_scripts": generated,
            "failures": failures,
        }

    return {
        "status": "success",
        "message": "All five scripts passed validation and were saved.",
        "episode_id": episode_id,
        "total": len(generated),
        "scripts": generated,
    }


def validate_saved_script(script_text, position):
    match = re.search(r"VOICEOVER:\s*(.*?)(?=\nVOICE DIRECTION:)", script_text, re.DOTALL)
    if not match:
        raise RuntimeError("Saved script has no complete VOICEOVER section.")
    words = re.findall(r"\b[\w’'-]+\b", match.group(1))
    if not 30 <= len(words) <= 100:
        raise RuntimeError("Saved voiceover must contain between 30 and 100 spoken words.")
    if f"STORY {position} OF 5" not in script_text:
        raise RuntimeError("Saved script has the wrong story position.")

    visual_section = re.search(
        r"VISUAL PLAN:\s*(.*?)(?=\nSOURCE:)",
        script_text,
        re.DOTALL,
    )
    if not visual_section:
        raise RuntimeError("Saved script has no complete VISUAL PLAN section.")

    visual_lines = [line.strip() for line in visual_section.group(1).splitlines() if line.strip()]
    if len(visual_lines) != 3:
        raise RuntimeError("Saved script must contain exactly 3 visual timestamp ranges.")

    legacy_start = (position - 1) * 24
    previous_end = legacy_start if visual_lines[0].startswith(f"{legacy_start // 60:02d}:{legacy_start % 60:02d}-") else 0
    legacy_format = previous_end == legacy_start and legacy_start != 0
    for line in visual_lines:
        timestamp = re.match(r"^(\d{2}):(\d{2})-(\d{2}):(\d{2})\s+—", line)
        if not timestamp:
            raise RuntimeError(f"Saved visual timestamp is invalid: {line}. Expected MM:SS-MM:SS.")
        start_seconds = int(timestamp.group(1)) * 60 + int(timestamp.group(2))
        end_seconds = int(timestamp.group(3)) * 60 + int(timestamp.group(4))
        if start_seconds != previous_end or end_seconds <= start_seconds:
            raise RuntimeError(f"Saved visual timestamp range in '{line}' is out of order or leaves a gap.")
        if legacy_format and end_seconds - start_seconds != 8:
            raise RuntimeError("Legacy saved visual beats must remain 8 seconds each.")
        previous_end = end_seconds

    if legacy_format:
        if previous_end != position * 24:
            raise RuntimeError("Saved legacy visual timestamps do not cover the full story slot.")
    elif previous_end < 8 or previous_end > 90:
        raise RuntimeError("Saved story-relative visual timeline must cover between 8 and 90 seconds.")
    return True


@router.put("/{script_id}")
def update_script(
    script_id: int,
    request: ScriptUpdate,
    db: Session = Depends(get_database),
):
    script = db.query(StoryScript).filter(StoryScript.id == script_id).first()
    if not script:
        raise HTTPException(status_code=404, detail="Script not found.")
    script.script_text = request.script_text.strip()
    script.status = "edited"
    db.commit()
    db.refresh(script)
    return {
        "message": "Script saved and confirmed by the database.",
        "saved": True,
        "saved_at": script.updated_at.isoformat() if script.updated_at else None,
        "script": serialize(script),
    }
