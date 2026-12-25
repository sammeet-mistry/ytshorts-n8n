import hashlib
import re
import wave
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_database
from app.audio.models import StoryAudio
from app.news.models import Episode, EpisodeStory, StoryScript

router = APIRouter(prefix="/audio", tags=["Voiceover Studio"])

BACKEND_DIR = Path(__file__).resolve().parents[2]
AUDIO_ROOT = BACKEND_DIR / "storage" / "episodes"
MODEL_ID = "bulbul:v4-flash"
DEFAULT_SPEAKER = "simran_en_customer"


class VoiceSettings(BaseModel):
    speaker: str = Field(default=DEFAULT_SPEAKER, min_length=2, max_length=120)
    pace: float = Field(default=1.0, ge=0.5, le=2.0)
    pitch: float = Field(default=0.0, ge=-0.5, le=0.5)
    loudness: float = Field(default=1.0, ge=0.1, le=2.5)
    temperature: float = Field(default=0.6, ge=0.01, le=1.0)


def extract_voiceover(script_text: str) -> str:
    match = re.search(
        r"VOICEOVER:\s*(.*?)(?=\nVOICE DIRECTION:|\nVISUAL PLAN:|\nSOURCE:|$)",
        script_text,
        re.IGNORECASE | re.DOTALL,
    )
    text = match.group(1).strip() if match else ""
    if not text:
        raise ValueError("This script has no VOICEOVER section. Save a valid script first.")
    if len(text) > 2500:
        raise ValueError("Sarvam REST TTS accepts up to 2,500 characters per request.")
    return text


def apply_pronunciation_dictionary(text: str) -> str:
    """Apply TTS-only phonetic hints without changing the saved narration or its hash."""
    replacements = (
        (r"\\bAjay\\s+Maken\\b", "Ajay May-ken"),
        (r"\\bAjay\\s+Poddar\\b", "Ajay Pod-dar"),
    )
    result = text
    for pattern, pronunciation in replacements:
        result = re.sub(pattern, pronunciation, result, flags=re.IGNORECASE)
    return result


def serialize_audio(item: StoryAudio) -> dict:
    return {
        "id": item.id,
        "episode_id": item.episode_id,
        "article_id": item.article_id,
        "script_id": item.script_id,
        "version": item.version,
        "provider": item.provider,
        "model": item.model,
        "speaker": item.speaker,
        "pace": item.pace,
        "pitch": item.pitch,
        "loudness": item.loudness,
        "temperature": item.temperature,
        "language_code": item.language_code,
        "audio_format": item.audio_format,
        "file_size_bytes": item.file_size_bytes,
        "duration_seconds": item.duration_seconds,
        "status": item.status,
        "is_approved": item.is_approved,
        "request_id": item.request_id,
        "error_message": item.error_message,
        "created_at": item.created_at.isoformat() if item.created_at else None,
        "approved_at": item.approved_at.isoformat() if item.approved_at else None,
        "file_url": f"/audio/{item.id}/file" if item.status == "completed" else None,
    }


def audio_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as audio_file:
        frames = audio_file.getnframes()
        rate = audio_file.getframerate()
        if rate <= 0 or frames <= 0:
            raise ValueError("Sarvam returned an empty WAV file.")
        return frames / float(rate)


def generate_for_script(script_id: int, db: Session, options: VoiceSettings) -> StoryAudio:
    script = db.query(StoryScript).filter(StoryScript.id == script_id).first()
    if not script:
        raise HTTPException(status_code=404, detail="Script not found.")

    episode = db.query(Episode).filter(Episode.id == script.episode_id).first()
    if not episode:
        raise HTTPException(status_code=404, detail="Episode not found.")
    if episode.status != "ready":
        raise HTTPException(status_code=400, detail="Approve the episode before generating voiceovers.")

    story = (
        db.query(EpisodeStory)
        .filter(
            EpisodeStory.episode_id == script.episode_id,
            EpisodeStory.article_id == script.article_id,
        )
        .first()
    )
    if not story:
        raise HTTPException(status_code=400, detail="The script is not part of this episode.")

    try:
        narration = extract_voiceover(script.script_text)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    api_key = settings.SARVAM_API_KEY
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="SARVAM_API_KEY is missing. Add it to backend/.env and restart the backend.",
        )

    version = (
        db.query(StoryAudio)
        .filter(StoryAudio.script_id == script.id)
        .count()
        + 1
    )
    record = StoryAudio(
        episode_id=script.episode_id,
        article_id=script.article_id,
        script_id=script.id,
        version=version,
        provider="sarvam",
        model=MODEL_ID,
        speaker=options.speaker,
        pace=options.pace,
        pitch=options.pitch,
        loudness=options.loudness,
        temperature=options.temperature,
        script_hash=hashlib.sha256(narration.encode("utf-8")).hexdigest(),
        language_code="en-IN",
        audio_format="wav",
        audio_path="",
        status="generating",
        is_approved=False,
        script_updated_at=script.updated_at,
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    output_dir = AUDIO_ROOT / f"episode_{script.episode_id:03d}" / f"story_{story.position:02d}"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"v{version}.wav"

    try:
        from sarvamai import SarvamAI
        from sarvamai.play import save

        client = SarvamAI(api_subscription_key=api_key)
        tts_text = apply_pronunciation_dictionary(narration)
        response = client.text_to_speech.convert(
            text=tts_text,
            model=MODEL_ID,
            language_code="en-IN",
            speaker=options.speaker,
            pace=options.pace,
            pitch=options.pitch,
            loudness=options.loudness,
            temperature=options.temperature,
            output_audio_codec="wav",
            speech_sample_rate=22050,
        )
        save(response, str(output_path))

        duration = audio_duration(output_path)
        if output_path.stat().st_size < 1000:
            raise ValueError("Generated audio file is unexpectedly small.")

        record.audio_path = str(output_path.relative_to(BACKEND_DIR)).replace("\\", "/")
        record.file_size_bytes = output_path.stat().st_size
        record.duration_seconds = round(duration, 2)
        record.status = "completed"
        request_id = getattr(response, "request_id", None)
        if request_id is None and isinstance(response, dict):
            request_id = response.get("request_id")
        record.request_id = str(request_id) if request_id else None
        record.error_message = None
        db.commit()
        db.refresh(record)
        return record
    except Exception as error:
        db.rollback()
        failed = db.query(StoryAudio).filter(StoryAudio.id == record.id).first()
        if failed:
            failed.status = "failed"
            failed.error_message = str(error)[:2000]
            db.commit()
            db.refresh(failed)
        if output_path.exists():
            output_path.unlink()
        raise HTTPException(status_code=502, detail=f"Sarvam voiceover generation failed: {error}") from error


@router.get("/episode/{episode_id}")
def list_episode_audio(episode_id: int, db: Session = Depends(get_database)):
    episode = db.query(Episode).filter(Episode.id == episode_id).first()
    if not episode:
        raise HTTPException(status_code=404, detail="Episode not found.")
    records = (
        db.query(StoryAudio)
        .filter(StoryAudio.episode_id == episode_id)
        .order_by(StoryAudio.article_id, StoryAudio.version.desc())
        .all()
    )
    return {"episode_id": episode_id, "total": len(records), "audio": [serialize_audio(item) for item in records]}


@router.post("/generate/{script_id}")
def generate_audio(
    script_id: int,
    options: VoiceSettings,
    db: Session = Depends(get_database),
):
    record = generate_for_script(script_id, db, options)
    return {"message": "Voiceover generated and saved.", "audio": serialize_audio(record)}


@router.post("/generate-batch/{episode_id}")
def generate_episode_audio(
    episode_id: int,
    options: VoiceSettings,
    db: Session = Depends(get_database),
):
    episode = db.query(Episode).filter(Episode.id == episode_id).first()
    if not episode:
        raise HTTPException(status_code=404, detail="Episode not found.")
    scripts = (
        db.query(StoryScript)
        .filter(StoryScript.episode_id == episode_id)
        .order_by(StoryScript.id)
        .all()
    )
    if not scripts:
        raise HTTPException(status_code=400, detail="Generate and save scripts before generating voiceovers.")

    results = []
    for script in scripts:
        try:
            record = generate_for_script(script.id, db, options)
            results.append({"script_id": script.id, "status": "success", "audio": serialize_audio(record)})
        except HTTPException as error:
            results.append({"script_id": script.id, "status": "failed", "error": str(error.detail)})
    failed = sum(1 for item in results if item["status"] == "failed")
    return {
        "status": "partial" if failed else "success",
        "message": f"Generated {len(results) - failed} of {len(results)} voiceovers.",
        "generated_count": len(results) - failed,
        "failed_count": failed,
        "results": results,
    }


@router.post("/{audio_id}/approve")
def approve_audio(audio_id: int, db: Session = Depends(get_database)):
    record = db.query(StoryAudio).filter(StoryAudio.id == audio_id).first()
    if not record:
        raise HTTPException(status_code=404, detail="Voiceover not found.")
    if record.status != "completed":
        raise HTTPException(status_code=400, detail="Only completed voiceovers can be approved.")
    script = db.query(StoryScript).filter(StoryScript.id == record.script_id).first()
    current_narration = extract_voiceover(script.script_text) if script else ""
    current_hash = hashlib.sha256(current_narration.encode("utf-8")).hexdigest() if current_narration else ""
    if not script or current_hash != record.script_hash:
        raise HTTPException(status_code=409, detail="The script changed after this voiceover was generated. Regenerate it before approval.")
    db.query(StoryAudio).filter(
        StoryAudio.script_id == record.script_id,
        StoryAudio.is_approved.is_(True),
    ).update({"is_approved": False, "approved_at": None})
    record.is_approved = True
    record.approved_at = datetime.utcnow()
    db.commit()
    db.refresh(record)
    return {"message": "Voiceover approved.", "audio": serialize_audio(record)}


@router.get("/{audio_id}/versions")
def audio_versions(audio_id: int, db: Session = Depends(get_database)):
    record = db.query(StoryAudio).filter(StoryAudio.id == audio_id).first()
    if not record:
        raise HTTPException(status_code=404, detail="Voiceover not found.")
    versions = (
        db.query(StoryAudio)
        .filter(StoryAudio.script_id == record.script_id)
        .order_by(StoryAudio.version.desc())
        .all()
    )
    return {"script_id": record.script_id, "versions": [serialize_audio(item) for item in versions]}


@router.get("/{audio_id}/file")
def get_audio_file(audio_id: int, db: Session = Depends(get_database)):
    record = db.query(StoryAudio).filter(StoryAudio.id == audio_id).first()
    if not record or record.status != "completed":
        raise HTTPException(status_code=404, detail="Completed voiceover file not found.")
    path = BACKEND_DIR / record.audio_path
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Voiceover file is missing from project storage.")
    return FileResponse(path, media_type="audio/wav", filename=f"episode_{record.episode_id}_audio_{record.id}.wav")
