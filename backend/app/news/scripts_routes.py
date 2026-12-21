from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_database
from app.news.models import Episode, EpisodeStory, StoryScript
from app.ai.service import generate_response

router = APIRouter(prefix="/scripts", tags=["Script Studio"])

class ScriptUpdate(BaseModel):
    script_text: str = Field(min_length=20, max_length=12000)


def serialize(script):
    return {"id": script.id, "episode_id": script.episode_id, "article_id": script.article_id, "title": script.article.title, "state": script.article.state, "source": script.article.source, "source_url": script.article.url, "script_text": script.script_text, "status": script.status, "updated_at": script.updated_at.isoformat() if script.updated_at else None}

@router.get("/{episode_id}")
def get_scripts(episode_id: int, db: Session = Depends(get_database)):
    episode = db.query(Episode).filter(Episode.id == episode_id).first()
    if not episode:
        raise HTTPException(status_code=404, detail="Episode not found.")
    scripts = db.query(StoryScript).filter(StoryScript.episode_id == episode_id).order_by(StoryScript.id).all()
    return {"episode_id": episode_id, "episode_status": episode.status, "total": len(scripts), "scripts": [serialize(item) for item in scripts]}

@router.post("/generate/{episode_id}")
def generate_scripts(episode_id: int, db: Session = Depends(get_database)):
    episode = db.query(Episode).filter(Episode.id == episode_id).first()
    if not episode:
        raise HTTPException(status_code=404, detail="Episode not found.")
    if episode.status != "ready":
        raise HTTPException(status_code=400, detail="Approve the episode before generating scripts.")
    stories = db.query(EpisodeStory).filter(EpisodeStory.episode_id == episode_id).order_by(EpisodeStory.position).all()
    if not stories:
        raise HTTPException(status_code=400, detail="This episode has no selected stories.")
    generated = []
    try:
        for item in stories:
            article = item.article
            existing = db.query(StoryScript).filter(StoryScript.episode_id == episode_id, StoryScript.article_id == article.id).first()
            prompt = f"""Write a factual, engaging 60-90 second YouTube Shorts news script in clear spoken English. Do not invent facts, quotes, numbers, motives or details. Use only the supplied information. If a detail is missing, omit it. Structure: HOOK, STORY, CLOSING. No camera directions.
TITLE: {article.title}
SUMMARY: {article.summary or ''}
EVENT: {article.event_description or ''}
LOCATION: {article.city or ''}, {article.state or ''}
EVENT DATE: {article.event_date or ''}
SOURCE: {article.source or ''}
SOURCE URL: {article.url}"""
            script_text = generate_response(prompt).strip()
            if not script_text:
                raise RuntimeError(f"AI returned an empty script for: {article.title}")
            if existing:
                existing.script_text = script_text
                existing.status = "generated"
                generated.append(existing)
            else:
                script = StoryScript(episode_id=episode_id, article_id=article.id, script_text=script_text, status="generated")
                db.add(script)
                generated.append(script)
        db.commit()
    except Exception as error:
        db.rollback()
        raise HTTPException(status_code=503, detail=f"Script generation failed: {error}")
    return {"message": f"Generated {len(generated)} scripts.", "total": len(generated), "scripts": [serialize(item) for item in generated]}

@router.put("/{script_id}")
def update_script(script_id: int, request: ScriptUpdate, db: Session = Depends(get_database)):
    script = db.query(StoryScript).filter(StoryScript.id == script_id).first()
    if not script:
        raise HTTPException(status_code=404, detail="Script not found.")
    script.script_text = request.script_text.strip()
    script.status = "edited"
    db.commit()
    db.refresh(script)
    return {"message":"Script saved.", "script":serialize(script)}
