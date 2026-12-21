import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from app.ai.service import generate_response
from app.database import get_database
from app.news.models import Episode, EpisodeScript, EpisodeStory

router = APIRouter(prefix="/scripts", tags=["Script Studio"])


class ScriptUpdate(BaseModel):
    script_text: str = Field(min_length=20, max_length=12000)


def count_words(text: str) -> int:
    return len(re.findall(r"\\b[\\w’'-]+\\b", text or ""))


def serialize(record: EpisodeScript):
    story = record.episode_story
    article = story.article
    return {
        "id": record.id,
        "episode_id": story.episode_id,
        "article_id": article.id,
        "position": story.position,
        "title": article.title,
        "state": article.state,
        "source": article.source,
        "source_url": article.url,
        "script_text": record.content,
        "word_count": record.word_count,
        "status": record.status,
        "updated_at": record.updated_at.isoformat() if record.updated_at else None,
    }


def script_prompt(article) -> str:
    return f"""Write a factual, engaging 60-90 second YouTube Shorts news script in clear spoken English.
Do not invent facts, quotes, numbers, motives or details. Use only the supplied information.
If a detail is missing, omit it. Structure: HOOK, STORY, CLOSING. No camera directions.

TITLE: {article.title}
SUMMARY: {article.summary or ""}
EVENT: {article.event_description or ""}
LOCATION: {article.city or ""}, {article.state or ""}
EVENT DATE: {article.event_date or ""}
SOURCE: {article.source or ""}
SOURCE URL: {article.url}"""


def load_script_query(db: Session):
    return db.query(EpisodeScript).options(
        joinedload(EpisodeScript.episode_story)
        .joinedload(EpisodeStory.article)
    )


@router.get("/{episode_id}")
def get_scripts(episode_id: int, db: Session = Depends(get_database)):
    episode = db.query(Episode).filter(Episode.id == episode_id).first()
    if not episode:
        raise HTTPException(status_code=404, detail="Episode not found.")

    records = (
        load_script_query(db)
        .join(EpisodeStory, EpisodeScript.episode_story_id == EpisodeStory.id)
        .filter(EpisodeStory.episode_id == episode_id)
        .order_by(EpisodeStory.position)
        .all()
    )
    scripts = [serialize(record) for record in records]
    return {
        "episode_id": episode_id,
        "episode_status": episode.status,
        "total": len(scripts),
        "scripts": scripts,
    }


@router.post("/generate/{episode_id}")
def generate_scripts(episode_id: int, db: Session = Depends(get_database)):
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
        .options(joinedload(EpisodeStory.article))
        .filter(EpisodeStory.episode_id == episode_id)
        .order_by(EpisodeStory.position)
        .all()
    )
    if len(stories) != 5:
        raise HTTPException(
            status_code=400,
            detail="An approved episode must contain exactly five stories.",
        )

    generated = []
    try:
        for story in stories:
            article = story.article
            record = (
                db.query(EpisodeScript)
                .filter(EpisodeScript.episode_story_id == story.id)
                .first()
            )

            script_text = generate_response(script_prompt(article)).strip()
            if not script_text:
                raise RuntimeError(
                    f"AI returned an empty script for: {article.title}"
                )

            if record is None:
                record = EpisodeScript(
                    episode_story_id=story.id,
                    content=script_text,
                    word_count=count_words(script_text),
                    status="generated",
                )
                db.add(record)
            else:
                record.content = script_text
                record.word_count = count_words(script_text)
                record.status = "generated"

            db.flush()
            generated.append(record)

        db.commit()
        for record in generated:
            db.refresh(record)
    except Exception as error:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail=f"Script generation failed: {error}",
        )

    return {
        "message": f"Generated {len(generated)} scripts.",
        "total": len(generated),
        "scripts": [serialize(record) for record in generated],
    }


@router.put("/{script_id}")
def update_script(
    script_id: int,
    request: ScriptUpdate,
    db: Session = Depends(get_database),
):
    record = (
        load_script_query(db)
        .filter(EpisodeScript.id == script_id)
        .first()
    )
    if not record:
        raise HTTPException(status_code=404, detail="Script not found.")

    record.content = request.script_text.strip()
    record.word_count = count_words(record.content)
    record.status = "edited"
    db.commit()
    db.refresh(record)
    return {"message": "Script saved.", "script": serialize(record)}
