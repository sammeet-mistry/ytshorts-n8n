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


def build_script_prompt(article, position, total_stories, episode_context):
    """
    Create one short story segment for a single five-story episode video.
    """
    return f"""
/no_think
You write scripts for Publicnewsbrief.com, a professional Indian news
video. ONE episode = ONE video containing FIVE stories. This prompt
writes only story {position} of {total_stories}. It is one part of the
same video, NOT a separate 120-second video.

EPISODE ORDER
{episode_context}

LENGTH
- Full video: about 120 seconds.
- Each story gets a 24-second slot; five slots make one 120-second video.
- Write about 45–50 spoken words for this story. Do not pad.
- Slot times: story 1 0:00–0:24; story 2 0:24–0:48;
  story 3 0:48–1:12; story 4 1:12–1:36;
  story 5 1:36–2:00.
- Story 1 opens the video naturally. Story 5 closes it.
- Stories 2–4 move straight into the next story.
- Do not add a separate intro or outro to every story.
- Keep each segment distinct; do not repeat facts from other stories.

VOICE
- Clear, calm, confident national news presenter.
- Natural spoken English; short, simple sentences.
- Steady pace, brief pauses after key facts.
- Serious when needed, never dramatic or promotional.
- Say Indian names and places clearly. Flag uncertain pronunciation.
- Write numbers and acronyms so a voice generator can read them.
- No stage directions inside the spoken words.

FACTS
- Use only the article data below. No web access.
- Never invent facts, dates, names, quotes, numbers, causes or outcomes.
- Separate event date from publication date.
- Use the event location, not the publisher's location.
- Never guess a city, district, incident point or coordinates.
- If location is unclear, say so and use an India/state overview.
- Attribute allegations and claims to the named source.
- A seizure or arrest does not prove guilt or a fall in crime.
- Avoid praise, hype, political views and claims not supported by facts.
- If facts are too thin, write a shorter segment and flag the gap.

VISUALS
- Vertical 9:16; use the existing Publicnewsbrief.com HTML template.
- Use the supplied state name as the map key; the template handles maps.
- No invented coordinates or precise pins.
- Use maps, labels, timelines and clean data graphics.
- Mark visuals as source material or illustrative. Never fake news footage.
- On-screen text: short, readable, no long sentences.
- End this segment with a smooth visual transition to the next story,
  except story 5, which gets the video close.

RETURN ONLY THIS FORMAT

STORY {position} OF {total_stories}
HEADLINE: One factual headline, max 10 words.
LOCATION: Scope; state; city/district if known; map treatment.
VOICEOVER: 40–50 words. Only words to be spoken.
VOICE DIRECTION: Presenter tone; pace; pause/emphasis; name
pronunciation notes. Not spoken aloud.
VISUAL PLAN: 2–3 short beats with time, map/graphic, camera move,
on-screen text and transition. Times must fit this 20–23 second slot.
SOURCE: Publisher and URL.
EDITOR FLAG: Missing or uncertain facts; write "None" if no material gap.

FINAL CHECK
- This is one of five segments in one 120-second episode video.
- No separate 120-second script.
- No repeated episode intro/outro.
- Voiceover is about 45–50 words unless the source cannot support it.
- Use the exact 24-second slot assigned to this story.
- Visual beats fit the slot.
- All five stories together cover about 120 seconds.
- Return this segment once only.

ARTICLE
Title: {article.title}
Summary: {article.summary or "Not supplied"}
Event: {article.event_description or "Not supplied"}
Scope: {getattr(article, "geo_scope", None) or "Not supplied"}
AI state: {getattr(article, "ai_state", None) or "Not supplied"}
State: {article.state or "Unknown"}
City: {article.city or "Unknown"}
District: {getattr(article, "district", None) or "Not supplied"}
Category: {article.category or "Not supplied"}
Event date: {getattr(article, "event_date", None) or "Not supplied"}
Date evidence: {getattr(article, "event_date_evidence", None) or "Not supplied"}
Published: {article.published_at or "Not supplied"}
Updated: {article.latest_update_at or "Not supplied"}
Publisher: {article.source or "Unknown"}
URL: {article.url or "Not supplied"}
Importance: {article.importance_score if article.importance_score is not None else "Not scored"}/100
Verification: {article.verification_status or "Not checked"}
Verification notes: {article.verification_notes or "Not supplied"}
Other sources: {article.corroborating_sources or "Not supplied"}
""".strip()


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

    if len(stories) != 5:
        raise HTTPException(
            status_code=400,
            detail=f"An episode video must contain exactly 5 stories. This episode has {len(stories)}.",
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

            episode_context = "\\n".join(
                f"{story_index}. {story.article.title} | "
                f"{story.article.state or 'Location unknown'}"
                for story_index, story in enumerate(stories, start=1)
            )
            prompt = build_script_prompt(
                article,
                position,
                len(stories),
                episode_context,
            )
            script_text = (generate_response(prompt) or "").strip() 
            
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
