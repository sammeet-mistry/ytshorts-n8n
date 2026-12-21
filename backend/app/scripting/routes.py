import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from app.ai.service import generate_response
from app.database import get_database
from app.news.models import Episode, EpisodeScript, EpisodeStory


router = APIRouter(prefix="/scripting", tags=["Script Studio"])


def count_words(text: str) -> int:
    return len(re.findall(r"\b[\w’'-]+\b", text or ""))


def script_payload(record: EpisodeScript, story: EpisodeStory):
    return {
        "id": record.id,
        "episode_story_id": record.episode_story_id,
        "position": story.position,
        "article_id": story.article.id,
        "article_title": story.article.title,
        "state": story.article.state,
        "content": record.content,
        "word_count": record.word_count,
        "status": record.status,
        "created_at": record.created_at.isoformat() if record.created_at else None,
        "updated_at": record.updated_at.isoformat() if record.updated_at else None,
    }


def build_prompt(story: EpisodeStory) -> str:
    article = story.article
    return f"""
You are the senior scriptwriter for India in 5 Stories, a factual Indian news
YouTube Shorts channel. Write a narration script for approximately 120 seconds.

STRICT FACTUAL RULES:
- Use ONLY facts in the source material below. Do not invent names, numbers,
  quotes, dates, motives, outcomes, locations, or causal claims.
- If a detail is not supplied, omit it. Never fill gaps with guesses.
- Attribute claims to the named source where appropriate.
- Do not imply independent verification beyond the supplied source details.
- Use clear, natural spoken English suitable for an Indian audience.
- Avoid sensationalism, clickbait, partisan framing and unsupported certainty.
- Do not mention that you are an AI.

EDITORIAL FORMAT:
- Target 240–270 spoken words (about 120 seconds at a measured pace).
- Start with a compelling but accurate one-sentence hook.
- Explain what happened, where, who is involved, why it matters, and what is
  known next. Only include sections supported by the source.
- End with a concise takeaway.
- Put production cues in separate square-bracketed lines, not counted as
  narration (for example [VISUAL: ...] and [ON SCREEN: ...]).
- Clearly label NARRATION and VISUAL CUES.
- Include source attribution and original source URL at the end.
- Return the script only, with no preamble or JSON.

STORY {story.position}:
Headline: {article.title}
Source: {article.source or "Not specified"}
URL: {article.url}
Published: {article.published_at or "Not specified"}
Latest update: {article.latest_update_at or "Not specified"}
Event date: {article.event_date or "Not specified"}
State: {article.state or "Not specified"}
City: {article.city or "Not specified"}
District: {article.district or "Not specified"}
Category: {article.category or "Not specified"}
Event description: {article.event_description or "Not supplied"}
Article summary: {article.summary or "Not supplied"}
Extraction confidence: {article.extraction_confidence if article.extraction_confidence is not None else "Not supplied"}
Event-date evidence: {article.event_date_evidence or "Not supplied"}
Verification status: {article.verification_status}
Verification notes: {article.verification_notes or "Not supplied"}
Corroborating source count: {article.corroborating_source_count or 0}
Scoring reason: {article.scoring_reason or "Not supplied"}
Importance score: {article.importance_score if article.importance_score is not None else "Not supplied"}/100
"""


@router.post("/episodes/{episode_id}/generate")
def generate_episode_scripts(episode_id: int, db: Session = Depends(get_database)):
    episode = (
        db.query(Episode)
        .options(joinedload(Episode.stories).joinedload(EpisodeStory.article))
        .filter(Episode.id == episode_id)
        .first()
    )
    if not episode:
        raise HTTPException(status_code=404, detail="Episode not found.")
    if episode.status != "ready" or len(episode.stories) != 5:
        raise HTTPException(
            status_code=409,
            detail="Scripts require a ready episode with exactly five selected stories.",
        )

    generated = []
    try:
        for story in sorted(episode.stories, key=lambda item: item.position):
            content = generate_response(build_prompt(story))
            if not content or not content.strip():
                raise RuntimeError(f"AI returned an empty script for story {story.position}.")
            record = (
                db.query(EpisodeScript)
                .filter(EpisodeScript.episode_story_id == story.id)
                .first()
            )
            if record is None:
                record = EpisodeScript(episode_story_id=story.id, content=content.strip())
                db.add(record)
            else:
                record.content = content.strip()
                record.status = "draft"
            record.word_count = count_words(record.content)
            db.flush()
            generated.append(script_payload(record, story))
        db.commit()
    except Exception as error:
        db.rollback()
        raise HTTPException(status_code=503, detail=f"Script generation failed: {error}")

    return {
        "status": "success",
        "message": f"Generated and saved {len(generated)} scripts.",
        "episode_id": episode_id,
        "scripts": generated,
    }


@router.get("/episodes/{episode_id}")
def get_episode_scripts(episode_id: int, db: Session = Depends(get_database)):
    episode = (
        db.query(Episode)
        .options(joinedload(Episode.stories).joinedload(EpisodeStory.article))
        .filter(Episode.id == episode_id)
        .first()
    )
    if not episode:
        raise HTTPException(status_code=404, detail="Episode not found.")
    records = db.query(EpisodeScript).all()
    by_story = {item.episode_story_id: item for item in records}
    scripts = []
    for story in sorted(episode.stories, key=lambda item: item.position):
        record = by_story.get(story.id)
        if record:
            scripts.append(script_payload(record, story))
    return {"episode_id": episode_id, "scripts": scripts}


class ScriptUpdate(BaseModel):
    content: str = Field(min_length=1)


@router.put("/scripts/{script_id}")
def update_script(script_id: int, payload: ScriptUpdate, db: Session = Depends(get_database)):
    record = (
        db.query(EpisodeScript)
        .options(joinedload(EpisodeScript.episode_story).joinedload(EpisodeStory.article))
        .filter(EpisodeScript.id == script_id)
        .first()
    )
    if not record:
        raise HTTPException(status_code=404, detail="Script not found.")
    record.content = payload.content.strip()
    record.word_count = count_words(record.content)
    record.status = "edited"
    db.commit()
    db.refresh(record)
    return script_payload(record, record.episode_story)


@router.post("/scripts/{script_id}/approve")
def approve_script(script_id: int, db: Session = Depends(get_database)):
    record = (
        db.query(EpisodeScript)
        .options(joinedload(EpisodeScript.episode_story).joinedload(EpisodeStory.article))
        .filter(EpisodeScript.id == script_id)
        .first()
    )
    if not record:
        raise HTTPException(status_code=404, detail="Script not found.")
    record.status = "approved"
    db.commit()
    db.refresh(record)
    return script_payload(record, record.episode_story)
