import hashlib
import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.audio.models import StoryAudio
from app.database import get_database
from app.news.models import Episode, EpisodeStory, StoryScript

router = APIRouter(prefix="/video", tags=["Video Studio"])
BACKEND_DIR = Path(__file__).resolve().parents[2]


def extract_voiceover(script_text: str) -> str:
    match = re.search(
        r"VOICEOVER:\\s*(.*?)(?=\\nVOICE DIRECTION:|\\nVISUAL PLAN:|\\nSOURCE:|$)",
        script_text or "",
        re.IGNORECASE | re.DOTALL,
    )
    return match.group(1).strip() if match else ""


def parse_visual_plan(script_text: str, audio_duration: float) -> list[dict]:
    section = re.search(
        r"VISUAL PLAN:\\s*(.*?)(?=\\nSOURCE:|\\nEDITOR FLAG:|$)",
        script_text or "",
        re.IGNORECASE | re.DOTALL,
    )
    if not section:
        return []

    beats = []
    for line in section.group(1).splitlines():
        line = line.strip()
        match = re.match(
            r"^(\\d{1,2}):(\\d{2})-(\\d{1,2}):(\\d{2})\\s*[—-]\\s*(.*?)(?:\\s*\\|\\s*On-screen:\\s*(.*))?$",
            line,
            re.IGNORECASE,
        )
        if not match:
            continue
        start = int(match.group(1)) * 60 + int(match.group(2))
        end = int(match.group(3)) * 60 + int(match.group(4))
        if end <= start:
            continue
        beats.append({
            "script_start_seconds": start,
            "script_end_seconds": end,
            "visual": match.group(5).strip(),
            "on_screen_text": (match.group(6) or "").strip(),
        })

    if not beats:
        return []

    planned_end = max(item["script_end_seconds"] for item in beats)
    if planned_end <= 0:
        return []

    # Existing script timestamps describe editorial proportions. Scale them to
    # the measured approved WAV duration; never assume the narration is 24 sec.
    scale = audio_duration / planned_end
    for beat in beats:
        beat["start_seconds"] = round(beat["script_start_seconds"] * scale, 3)
        beat["end_seconds"] = round(beat["script_end_seconds"] * scale, 3)
    beats[-1]["end_seconds"] = round(audio_duration, 3)
    return beats


def serialize_story(story: EpisodeStory, script: StoryScript | None, audio: StoryAudio | None) -> dict:
    article = story.article
    problems = []
    narration = extract_voiceover(script.script_text) if script else ""
    current_hash = hashlib.sha256(narration.encode("utf-8")).hexdigest() if narration else None
    script_matches_audio = bool(audio and current_hash and current_hash == audio.script_hash)
    audio_path = (BACKEND_DIR / audio.audio_path) if audio and audio.audio_path else None
    audio_file_exists = bool(audio_path and audio_path.is_file())

    if not script:
        problems.append("Saved script is missing.")
    elif not narration:
        problems.append("Script has no VOICEOVER section.")
    if not audio:
        problems.append("No voiceover has been generated.")
    elif audio.status != "completed":
        problems.append(f"Latest voiceover status is {audio.status}.")
    elif not audio.is_approved:
        problems.append("Voiceover has not been approved.")
    elif not script_matches_audio:
        problems.append("Script changed after this voiceover was generated. Regenerate and approve the voiceover.")
    elif not audio_file_exists:
        problems.append("Approved voiceover file is missing from project storage.")

    duration = float(audio.duration_seconds or 0) if audio else 0
    visual_plan = parse_visual_plan(script.script_text, duration) if script and duration else []
    if script and not visual_plan:
        problems.append("Script visual plan could not be parsed.")

    ready = not problems
    return {
        "position": story.position,
        "article_id": story.article_id,
        "title": article.title,
        "state": article.state,
        "script_id": script.id if script else None,
        "script_status": script.status if script else None,
        "script_updated_at": script.updated_at.isoformat() if script and script.updated_at else None,
        "audio_id": audio.id if audio else None,
        "audio_version": audio.version if audio else None,
        "audio_status": audio.status if audio else None,
        "audio_approved": bool(audio and audio.is_approved),
        "audio_duration_seconds": duration or None,
        "audio_file_url": f"/audio/{audio.id}/file" if ready and audio else None,
        "script_matches_audio": script_matches_audio,
        "visual_plan": visual_plan,
        "ready_for_video": ready,
        "problems": problems,
    }


@router.get("/episode/{episode_id}/manifest")
def get_video_manifest(episode_id: int, db: Session = Depends(get_database)):
    episode = db.query(Episode).filter(Episode.id == episode_id).first()
    if not episode:
        raise HTTPException(status_code=404, detail="Episode not found.")

    stories = (
        db.query(EpisodeStory)
        .filter(EpisodeStory.episode_id == episode_id)
        .order_by(EpisodeStory.position)
        .all()
    )
    scripts = (
        db.query(StoryScript)
        .filter(StoryScript.episode_id == episode_id)
        .all()
    )
    scripts_by_article = {item.article_id: item for item in scripts}
    script_ids = [item.id for item in scripts]
    audios = (
        db.query(StoryAudio)
        .filter(
            StoryAudio.episode_id == episode_id,
            StoryAudio.script_id.in_(script_ids) if script_ids else False,
        )
        .order_by(StoryAudio.version.desc())
        .all()
    )
    latest_audio = {}
    approved_audio = {}
    for item in audios:
        latest_audio.setdefault(item.script_id, item)
        if item.is_approved and item.status == "completed":
            approved_audio.setdefault(item.script_id, item)

    result = []
    for story in stories:
        script = scripts_by_article.get(story.article_id)
        audio = approved_audio.get(script.id) if script else None
        result.append(serialize_story(story, script, audio))

    ready_count = sum(1 for item in result if item["ready_for_video"])
    return {
        "episode_id": episode.id,
        "episode_title": episode.title,
        "episode_status": episode.status,
        "story_count": len(result),
        "ready_count": ready_count,
        "all_ready": len(result) == 5 and ready_count == 5,
        "stories": result,
        "policy": {
            "voiceover_source": "existing_approved_audio_only",
            "regenerate_voiceover_during_video": False,
            "timing_source": "measured_audio_duration",
            "script_audio_hash_validation": True,
        },
    }
