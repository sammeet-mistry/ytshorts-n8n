import json
import re
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from app.database import get_database
from app.ai.service import generate_response
from app.news.models import Episode, EpisodeStory, NewsArticle
from app.news.script_models import EpisodeScript, EpisodeScriptVersion


router = APIRouter(
    prefix="/scripts",
    tags=["Episode Script Engine"],
)


# ---------------------------------------------------------
# REQUEST MODELS
# ---------------------------------------------------------

class ScriptUpdateRequest(BaseModel):
    script_data: dict[str, Any] = Field(
        ...,
        description="Complete edited script JSON.",
    )


# ---------------------------------------------------------
# ARTICLE CONTEXT
# ---------------------------------------------------------

def build_article_context(article: NewsArticle) -> dict[str, Any]:
    """
    Build context using fields that actually exist
    in the NewsArticle database model.
    """

    return {
        "article_id": article.id,
        "title": article.title,
        "source": article.source,
        "url": article.url,
        "summary": article.summary,
        "state": article.state,
        "city": article.city,
        "district": article.district,
        "category": article.category,
        "event_description": article.event_description,
        "event_date": (
            article.event_date.isoformat()
            if article.event_date
            else None
        ),
        "event_at": (
            article.event_at.isoformat()
            if article.event_at
            else None
        ),
        "published_at": (
            article.published_at.isoformat()
            if article.published_at
            else None
        ),
        "latest_update_at": (
            article.latest_update_at.isoformat()
            if article.latest_update_at
            else None
        ),
        "importance_score": article.importance_score,
        "verification_status": article.verification_status,
        "verification_notes": article.verification_notes,
        "corroborating_sources": article.corroborating_sources,
        "corroborating_source_count": article.corroborating_source_count,
    }


# ---------------------------------------------------------
# AI PROMPT
# ---------------------------------------------------------

def build_script_prompt(article_context: dict[str, Any]) -> str:
    article_json = json.dumps(
        article_context,
        ensure_ascii=False,
        indent=2,
        default=str,
    )

    return f"""
You are the senior news scriptwriter for an Indian news channel
called "India in 5 Stories".

Your task is to turn the supplied verified news article into
a compelling YouTube Shorts news script.

ARTICLE INFORMATION:
{article_json}

EDITORIAL RULES:

1. Use only facts contained in the supplied article information.
2. Do not invent names, dates, statistics, quotes, locations,
   explanations, or developments.
3. Do not present assumptions as confirmed facts.
4. If information is missing, leave it out.
5. Use clear, natural Indian English.
6. Keep the narration engaging, factual, and easy to understand.
7. Explain why the story matters to ordinary people.
8. Avoid unnecessary dramatic language and clickbait.
9. Do not add political bias or unsupported opinions.
10. Preserve the exact source URL in source_references.
11. Target a total video duration of approximately 90 seconds.
12. The final estimated duration must be between 60 and 120 seconds.

OUTPUT FORMAT:

Return ONLY valid JSON. Do not use Markdown code fences.
Do not include explanations before or after the JSON.

Use this exact structure:

{{
    "hook": "An engaging opening sentence.",
    "narration": "The complete voiceover narration.",
    "scenes": [
        {{
            "scene_number": 1,
            "duration_seconds": 8,
            "narration": "The narration for this scene.",
            "visual_direction": "Describe the visual required.",
            "on_screen_text": "Short text displayed on screen.",
            "visual_type": "image"
        }}
    ],
    "closing_line": "A concise closing sentence.",
    "estimated_duration_seconds": 90,
    "source_references": [
        {{
            "source": "Original publisher",
            "url": "Exact supplied article URL"
        }}
    ]
}}

SCENE RULES:

- Break the narration into logical scenes.
- Each scene should have a duration between 3 and 15 seconds.
- Scene narration must collectively represent the complete narration.
- Visual directions must be specific and useful for video production.
- Do not describe visuals that imply unverified events.
- visual_type must be one of:
  "image", "video", "map", "graphic", "text".

Return valid JSON only.
"""


# ---------------------------------------------------------
# JSON PARSING
# ---------------------------------------------------------

def parse_ai_json(response: str) -> dict[str, Any]:
    """
    Parse JSON returned by the AI.

    The response must be a non-empty string.
    """

    if not isinstance(response, str) or not response.strip():
        raise ValueError("AI returned an empty response.")

    cleaned = response.strip()

    # Remove Markdown code fences if the model adds them.
    cleaned = re.sub(
        r"^```(?:json)?\s*",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )

    cleaned = re.sub(r"\s*```$", "", cleaned)

    try:
        parsed = json.loads(cleaned)

    except json.JSONDecodeError:
        # Fallback: extract the first complete JSON object.
        start = cleaned.find("{")
        end = cleaned.rfind("}")

        if start == -1 or end == -1 or end <= start:
            raise ValueError(
                "AI response did not contain a valid JSON object."
            )

        try:
            parsed = json.loads(cleaned[start:end + 1])

        except json.JSONDecodeError as error:
            raise ValueError(
                f"Could not parse AI JSON: {error}"
            ) from error

    if not isinstance(parsed, dict):
        raise ValueError("AI response must be a JSON object.")

    return parsed


# ---------------------------------------------------------
# SCRIPT VALIDATION
# ---------------------------------------------------------

def validate_script(script_data: dict[str, Any]) -> dict[str, Any]:
    required_fields = [
        "hook",
        "narration",
        "scenes",
        "closing_line",
        "estimated_duration_seconds",
        "source_references",
    ]

    for field in required_fields:
        if field not in script_data:
            raise ValueError(
                f"Generated script is missing required field: {field}"
            )

    if not isinstance(script_data["hook"], str) or not script_data["hook"].strip():
        raise ValueError("Script hook is empty or invalid.")

    if (
        not isinstance(script_data["narration"], str)
        or not script_data["narration"].strip()
    ):
        raise ValueError("Script narration is empty or invalid.")

    if not isinstance(script_data["scenes"], list) or not script_data["scenes"]:
        raise ValueError("Script must contain at least one scene.")

    if not isinstance(script_data["source_references"], list):
        raise ValueError("source_references must be a list.")

    try:
        duration = int(script_data["estimated_duration_seconds"])
    except (TypeError, ValueError) as error:
        raise ValueError("Estimated duration must be a number.") from error

    if not 60 <= duration <= 120:
        raise ValueError(
            f"Script duration must be between 60 and 120 seconds. "
            f"Received: {duration}"
        )

    valid_visual_types = {
        "image",
        "video",
        "map",
        "graphic",
        "text",
    }

    for index, scene in enumerate(script_data["scenes"], start=1):
        if not isinstance(scene, dict):
            raise ValueError(f"Scene {index} must be a JSON object.")

        required_scene_fields = [
            "scene_number",
            "duration_seconds",
            "narration",
            "visual_direction",
            "on_screen_text",
            "visual_type",
        ]

        for field in required_scene_fields:
            if field not in scene:
                raise ValueError(
                    f"Scene {index} is missing field: {field}"
                )

        if not isinstance(scene["narration"], str):
            raise ValueError(
                f"Scene {index} narration must be text."
            )

        if not isinstance(scene["visual_direction"], str):
            raise ValueError(
                f"Scene {index} visual_direction must be text."
            )

        try:
            scene_duration = int(scene["duration_seconds"])
        except (TypeError, ValueError) as error:
            raise ValueError(
                f"Scene {index} has an invalid duration."
            ) from error

        if not 3 <= scene_duration <= 15:
            raise ValueError(
                f"Scene {index} duration must be between 3 and 15 seconds."
            )

        if scene["visual_type"] not in valid_visual_types:
            raise ValueError(
                f"Scene {index} has an invalid visual_type."
            )

    script_data["estimated_duration_seconds"] = duration

    return script_data


# ---------------------------------------------------------
# GENERATE SCRIPT
# ---------------------------------------------------------

def generate_script_for_article(
    article: NewsArticle,
) -> dict[str, Any]:
    """
    Generate and validate a script for one news article.
    """

    article_context = build_article_context(article)
    prompt = build_script_prompt(article_context)

    # generate_response now guarantees a non-empty str
    # or raises RuntimeError.
    response: str = generate_response(prompt)

    script_data = parse_ai_json(response)

    return validate_script(script_data)


# ---------------------------------------------------------
# SCRIPT VERSION HISTORY
# ---------------------------------------------------------

def save_script_version(
    db: Session,
    script: EpisodeScript,
    change_type: str,
) -> None:
    """
    Save the current script before changing it.
    """

    version_record = EpisodeScriptVersion(
        script_id=script.id,
        version=script.version,
        script_data=deepcopy(script.script_data),
        change_type=change_type,
    )

    db.add(version_record)


# ---------------------------------------------------------
# SERIALIZATION
# ---------------------------------------------------------

def serialize_script(script: EpisodeScript) -> dict[str, Any]:
    return {
        "id": script.id,
        "episode_id": script.episode_id,
        "article_id": script.article_id,
        "version": script.version,
        "status": script.status,
        "script_data": script.script_data,
        "generated_at": script.generated_at,
        "updated_at": script.updated_at,
        "approved_at": script.approved_at,
    }


# ---------------------------------------------------------
# GENERATE ALL EPISODE SCRIPTS
# ---------------------------------------------------------

@router.post("/episodes/{episode_id}/generate")
def generate_episode_scripts(
    episode_id: int,
    force: bool = Query(
        default=False,
        description="Regenerate scripts even if they already exist.",
    ),
    db: Session = Depends(get_database),
):
    episode = (
        db.query(Episode)
        .options(
            joinedload(Episode.stories)
            .joinedload(EpisodeStory.article)
        )
        .filter(Episode.id == episode_id)
        .first()
    )

    if not episode:
        raise HTTPException(
            status_code=404,
            detail="Episode not found.",
        )

    if episode.status != "ready":
        raise HTTPException(
            status_code=400,
            detail=(
                "Episode must have status 'ready' before scripts "
                "can be generated."
            ),
        )

    if len(episode.stories) != 5:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Episode must contain exactly 5 selected stories. "
                f"Currently contains {len(episode.stories)}."
            ),
        )

    results = []
    successful = 0
    failed = 0
    skipped = 0

    for episode_story in episode.stories:
        article = episode_story.article

        if article is None:
            failed += 1
            results.append({
                "article_id": episode_story.article_id,
                "status": "failed",
                "error": "Selected article could not be loaded.",
            })
            continue

        existing_script = (
            db.query(EpisodeScript)
            .filter(
                EpisodeScript.episode_id == episode_id,
                EpisodeScript.article_id == article.id,
            )
            .first()
        )

        if existing_script and not force:
            skipped += 1
            results.append({
                "article_id": article.id,
                "script_id": existing_script.id,
                "status": "skipped",
                "message": "Script already exists.",
            })
            continue

        try:
            new_script_data = generate_script_for_article(article)

            if existing_script:
                save_script_version(
                    db,
                    existing_script,
                    change_type="regenerated",
                )

                existing_script.script_data = new_script_data
                existing_script.version += 1
                existing_script.status = "draft"
                existing_script.approved_at = None
                existing_script.updated_at = datetime.now(timezone.utc)

                db.commit()
                db.refresh(existing_script)

                script_id = existing_script.id
                version = existing_script.version

            else:
                new_script = EpisodeScript(
                    episode_id=episode_id,
                    article_id=article.id,
                    version=1,
                    status="draft",
                    script_data=new_script_data,
                )

                db.add(new_script)
                db.commit()
                db.refresh(new_script)

                script_id = new_script.id
                version = new_script.version

            successful += 1

            results.append({
                "article_id": article.id,
                "script_id": script_id,
                "version": version,
                "status": "generated",
            })

        except Exception as error:
            db.rollback()

            failed += 1

            results.append({
                "article_id": article.id,
                "status": "failed",
                "error": str(error),
            })

    return {
        "episode_id": episode_id,
        "total_stories": len(episode.stories),
        "successful": successful,
        "failed": failed,
        "skipped": skipped,
        "results": results,
    }


# ---------------------------------------------------------
# GET ALL SCRIPTS FOR AN EPISODE
# ---------------------------------------------------------

@router.get("/episodes/{episode_id}")
def get_episode_scripts(
    episode_id: int,
    db: Session = Depends(get_database),
):
    episode = db.query(Episode).filter(
        Episode.id == episode_id
    ).first()

    if not episode:
        raise HTTPException(
            status_code=404,
            detail="Episode not found.",
        )

    scripts = (
        db.query(EpisodeScript)
        .filter(EpisodeScript.episode_id == episode_id)
        .order_by(EpisodeScript.article_id)
        .all()
    )

    return {
        "episode_id": episode_id,
        "total_scripts": len(scripts),
        "scripts": [
            serialize_script(script)
            for script in scripts
        ],
    }


# ---------------------------------------------------------
# GET ONE SCRIPT
# ---------------------------------------------------------

@router.get("/{script_id}")
def get_script(
    script_id: int,
    db: Session = Depends(get_database),
):
    script = db.query(EpisodeScript).filter(
        EpisodeScript.id == script_id
    ).first()

    if not script:
        raise HTTPException(
            status_code=404,
            detail="Script not found.",
        )

    return serialize_script(script)


# ---------------------------------------------------------
# EDIT SCRIPT
# ---------------------------------------------------------

@router.put("/{script_id}")
def update_script(
    script_id: int,
    request: ScriptUpdateRequest,
    db: Session = Depends(get_database),
):
    script = db.query(EpisodeScript).filter(
        EpisodeScript.id == script_id
    ).first()

    if not script:
        raise HTTPException(
            status_code=404,
            detail="Script not found.",
        )

    try:
        updated_data = validate_script(
            deepcopy(request.script_data)
        )

        save_script_version(
            db,
            script,
            change_type="edited",
        )

        script.script_data = updated_data
        script.version += 1
        script.status = "draft"
        script.approved_at = None
        script.updated_at = datetime.now(timezone.utc)

        db.commit()
        db.refresh(script)

        return {
            "message": "Script updated successfully.",
            "script": serialize_script(script),
        }

    except ValueError as error:
        db.rollback()

        raise HTTPException(
            status_code=422,
            detail=str(error),
        ) from error

    except Exception:
        db.rollback()
        raise


# ---------------------------------------------------------
# REGENERATE ONE SCRIPT
# ---------------------------------------------------------

@router.post("/{script_id}/regenerate")
def regenerate_script(
    script_id: int,
    db: Session = Depends(get_database),
):
    script = db.query(EpisodeScript).filter(
        EpisodeScript.id == script_id
    ).first()

    if not script:
        raise HTTPException(
            status_code=404,
            detail="Script not found.",
        )

    article = db.query(NewsArticle).filter(
        NewsArticle.id == script.article_id
    ).first()

    if not article:
        raise HTTPException(
            status_code=404,
            detail="Original news article not found.",
        )

    try:
        new_script_data = generate_script_for_article(article)

        save_script_version(
            db,
            script,
            change_type="regenerated",
        )

        script.script_data = new_script_data
        script.version += 1
        script.status = "draft"
        script.approved_at = None
        script.updated_at = datetime.now(timezone.utc)

        db.commit()
        db.refresh(script)

        return {
            "message": "Script regenerated successfully.",
            "script": serialize_script(script),
        }

    except Exception as error:
        db.rollback()

        raise HTTPException(
            status_code=500,
            detail=f"Script regeneration failed: {error}",
        ) from error


# ---------------------------------------------------------
# APPROVE SCRIPT
# ---------------------------------------------------------

@router.post("/{script_id}/approve")
def approve_script(
    script_id: int,
    db: Session = Depends(get_database),
):
    script = db.query(EpisodeScript).filter(
        EpisodeScript.id == script_id
    ).first()

    if not script:
        raise HTTPException(
            status_code=404,
            detail="Script not found.",
        )

    try:
        validate_script(deepcopy(script.script_data))

        script.status = "approved"
        script.approved_at = datetime.now(timezone.utc)

        db.commit()
        db.refresh(script)

        return {
            "message": "Script approved successfully.",
            "script": serialize_script(script),
        }

    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        ) from error


# ---------------------------------------------------------
# GET SCRIPT VERSION HISTORY
# ---------------------------------------------------------

@router.get("/{script_id}/versions")
def get_script_versions(
    script_id: int,
    db: Session = Depends(get_database),
):
    script = db.query(EpisodeScript).filter(
        EpisodeScript.id == script_id
    ).first()

    if not script:
        raise HTTPException(
            status_code=404,
            detail="Script not found.",
        )

    versions = (
        db.query(EpisodeScriptVersion)
        .filter(EpisodeScriptVersion.script_id == script_id)
        .order_by(EpisodeScriptVersion.version.desc())
        .all()
    )

    return {
        "script_id": script_id,
        "current_version": script.version,
        "versions": [
            {
                "id": version.id,
                "version": version.version,
                "change_type": version.change_type,
                "script_data": version.script_data,
                "created_at": version.created_at,
            }
            for version in versions
        ],
    }