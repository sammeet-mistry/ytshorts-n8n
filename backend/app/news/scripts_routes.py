from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_database
from app.news.models import Episode, EpisodeStory, StoryScript
from app.ai.service import generate_response


router = APIRouter(prefix="/scripts", tags=["Script Studio"])


class ScriptUpdate(BaseModel):
    script_text: str = Field(min_length=20, max_length=20000)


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
        "updated_at": (
            script.updated_at.isoformat()
            if script.updated_at else None
        ),
    }


def build_script_prompt(article):
    """
    Generate one standalone, template-ready YouTube Short per selected story.
    The output is a production script, not a general news summary.
    """
    return f"""
/no_think

You are the lead writer for Publicnewsbrief.com, an Indian news YouTube
Shorts production system.

Create ONE complete, factual, production-ready vertical video script for
the news story supplied below.

TARGET VIDEO:
- Approximately 120 seconds.
- 9:16 vertical format.
- Animated geographical news explainer.
- No human presenter and no talking-head shots.
- Visual language: 3D Earth, satellite-style map movement, India map,
  state/city zooms, animated markers, clean headlines, captions and
  data overlays.
- Clear, natural spoken English suitable for AI voiceover.

NON-NEGOTIABLE FACTUAL RULES:
1. Use only facts in the supplied article information.
2. Never invent quotes, numbers, dates, casualties, motives, locations,
   government decisions or outcomes.
3. Do not present the publication date as the event date.
4. If the event date is unknown, do not guess it.
5. Separate confirmed facts from claims or allegations.
6. Attribute claims to the named source or person when appropriate.
7. If the supplied information is insufficient for a 120-second factual
   script, say so clearly in a short "EDITOR REVIEW" note. Do not pad
   the script with invented context.
8. Do not add unrelated background merely to reach the duration.
9. Do not invent coordinates. If precise coordinates are not supplied,
   provide a location search label and mark coordinates as "LOOKUP_REQUIRED".

OUTPUT FORMAT:

TITLE:
A concise, engaging headline.

STORY LOCATION:
State, city/district if known, and map search label.
Coordinates: supplied coordinates only, otherwise LOOKUP_REQUIRED.

TARGET DURATION:
Approximately 120 seconds.

VOICEOVER:
Write the complete narration in natural spoken English. Target roughly
230-270 words only when the source material supports that much detail.

SCENE-BY-SCENE VIDEO TEMPLATE:
For every scene include:
- Time range (start-end seconds; all scenes together approximately 120s)
- Scene purpose
- Voiceover (exact narration for that scene)
- Visual instructions (Earth/India/state/city map, camera movement,
  markers, animation, relevant footage or graphic)
- On-screen headline
- Caption / key fact overlay
- Transition to next scene

Use this story flow:
1. Opening hook.
2. Establish India and the relevant location.
3. Explain what happened.
4. Add the most important verified details and context.
5. Explain the confirmed impact or next development, if supplied.
6. Closing takeaway and source attribution.

SOURCE AND VERIFICATION:
- Original source name:
- Original source URL:
- Publication timestamp:
- Latest update timestamp:
- Event date (only if supported):
- Facts that need editorial verification:
- Claims or details that must not be stated as confirmed:

EDITOR REVIEW:
List any material gaps that prevent a fully supported script. Write "None"
only when the supplied information is sufficient.

ARTICLE INFORMATION:
Title: {article.title}
Summary: {article.summary or "Not supplied"}
Event description: {article.event_description or "Not supplied"}
Location: {article.city or "Unknown city"}, {article.state or "Unknown state"}
District: {article.district or "Not supplied"}
Category: {article.category or "Not supplied"}
Event date: {article.event_date or "Not established"}
Event date evidence: {article.event_date_evidence or "Not supplied"}
Published at: {article.published_at or "Not supplied"}
Latest update at: {article.latest_update_at or "Not supplied"}
Publisher: {article.source or "Unknown"}
Source URL: {article.url}
Importance score: {article.importance_score if article.importance_score is not None else "Not scored"}/100
Scoring rationale: {article.scoring_reason or "Not supplied"}
Verification status: {article.verification_status or "Not checked"}
Verification notes: {article.verification_notes or "Not supplied"}
Other reporting sources: {article.corroborating_sources or "Not supplied"}

Return the script in the exact labelled structure above. Do not return JSON,
markdown code fences, production commentary or an introductory sentence.
"""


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
            results.append({
                "episode_id": episode_id, "status": "failed",
                "message": str(error.detail), "generated_count": 0,
                "failed_count": 0, "failures": [], "scripts": [],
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
        raise HTTPException(
            status_code=400,
            detail="Approve the episode before generating scripts.",
        )

    stories = (
        db.query(EpisodeStory)
        .filter(EpisodeStory.episode_id == episode_id)
        .order_by(EpisodeStory.position)
        .all()
    )

    if not stories:
        raise HTTPException(
            status_code=400,
            detail="This episode has no selected stories.",
        )

    generated = []
    failures = []

    # Commit each story independently. A failure on story 4 must not roll
    # back scripts already generated and saved for stories 1-3.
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

            # By default, preserve completed/edited scripts and only generate
            # missing ones. Set force=true when an editor intentionally wants
            # to regenerate every selected story.
            if existing and not force and existing.status in {"generated", "edited"}:
                generated.append(serialize(existing))
                continue

            prompt = build_script_prompt(article)
            script_text = generate_response(prompt).strip()

            if not script_text:
                raise RuntimeError("AI returned an empty script.")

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
            "message": (
                f"Saved {len(generated)} script(s); "
                f"{len(failures)} story/stories need retry."
            ),
            "episode_id": episode_id,
            "total_stories": len(stories),
            "generated_count": len(generated),
            "failed_count": len(failures),
            "generated_scripts": generated,
            "failures": failures,
            "retry_note": (
                "Run generation again to retry failed stories. "
                "Previously saved scripts remain in the database."
            ),
        }

    return {
        "status": "success",
        "message": f"Confirmed {len(generated)} saved scripts.",
        "episode_id": episode_id,
        "total": len(generated),
        "scripts": generated,
    }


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
