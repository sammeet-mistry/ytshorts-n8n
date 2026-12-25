import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import re
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.audio.models import StoryAudio
from app.database import get_database
from app.news.models import Episode, EpisodeStory, StoryScript
from app.video.models import VideoRender

router = APIRouter(prefix="/video", tags=["Video Studio"])
BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_DIR = BACKEND_DIR.parent
FRONTEND_DIR = PROJECT_DIR / "frontend"
RENDER_ROOT = BACKEND_DIR / "storage" / "videos"
REMOTION_ASSETS = FRONTEND_DIR / "public" / "render-assets"

TIME_RANGE_RE = re.compile(
    r"(?P<start_min>\d{1,2}):(?P<start_sec>[0-5]\d)\s*[-–—]\s*"
    r"(?P<end_min>\d{1,2}):(?P<end_sec>[0-5]\d)"
)


def extract_voiceover(script_text: str) -> str:
    match = re.search(
        r"VOICEOVER:\s*(.*?)(?=\nVOICE DIRECTION:|\nVISUAL PLAN:|\nSOURCE:|$)",
        script_text or "",
        re.IGNORECASE | re.DOTALL,
    )
    return match.group(1).strip() if match else ""


def _clean_visual_chunk(chunk: str) -> tuple[str, str]:
    chunk = re.sub(r"^[\s•*–—-]+", "", chunk.strip())
    chunk = re.sub(r"^(?:visual|scene)\s*:\s*", "", chunk, flags=re.IGNORECASE)

    # Script versions have used both "Text:" and "On-screen:" labels.
    label = re.search(
        r"(?:\|\s*)?(?:on[- ]screen(?:\s+text)?|screen\s+text|text)\s*:\s*",
        chunk,
        re.IGNORECASE,
    )
    if label:
        visual = chunk[:label.start()].strip(" \t|—–-")
        on_screen = chunk[label.end():].strip()
    else:
        visual = chunk.strip()
        on_screen = ""

    # Remove wrapping bullets/formatting without altering the narration.
    visual = re.sub(r"^[\s•*]+|[\s•*]+$", "", visual)
    on_screen = re.sub(r"^[\s•*]+|[\s•*]+$", "", on_screen)
    return visual, on_screen


def parse_visual_plan(script_text: str, audio_duration: float, story_position: int) -> list[dict]:
    """Parse saved visual plans across legacy and current script formatting.

    The plan is story-relative for new scripts. Legacy episode-relative 24-second
    slots remain supported. Scene boundaries are scaled to the measured approved
    WAV duration; narration and audio files are never modified here.
    """
    if not script_text or audio_duration <= 0 or not 1 <= story_position <= 5:
        return []

    section = re.search(
        r"VISUAL\s+PLAN(?:\s*\([^\n)]*\))?\s*:?[ \t]*(.*?)(?=\n\s*(?:SOURCE(?:S)?|EDITOR\s+FLAG|EDITORIAL\s+NOTES?)\s*:|$)",
        script_text,
        re.IGNORECASE | re.DOTALL,
    )
    if not section:
        return []

    plan_text = section.group(1).strip()
    # Accept plain lines, Markdown bullets, numbered items, and en/em-dash ranges.
    timestamp_re = re.compile(
        r"(?m)^\s*\|?\s*(?:(?:[-*•]\s*)|(?:\d{1,2}[.)]\s*))?"
        r"(?:\*\*)?(?P<start_min>\d{1,2}):(?P<start_sec>[0-5]\d)"
        r"(?:\s*[-–—]\s*(?P<end_min>\d{1,2}):(?P<end_sec>[0-5]\d))?"
        r"(?:\*\*)?\s*(?:\|\s*)?(?:[—–:]\s*)?"
    )
    matches = list(timestamp_re.finditer(plan_text))
    if len(matches) != 3:
        return []

    parsed = []
    for index, time_match in enumerate(matches):
        start = int(time_match.group("start_min")) * 60 + int(time_match.group("start_sec"))
        explicit_end = None
        if time_match.group("end_min") is not None:
            explicit_end = int(time_match.group("end_min")) * 60 + int(time_match.group("end_sec"))

        chunk_end = matches[index + 1].start() if index + 1 < len(matches) else len(plan_text)
        chunk = plan_text[time_match.end():chunk_end].strip()
        chunk = re.sub(r"^[\s•*–—-]+", "", chunk)
        chunk = re.sub(r"^(?:visual|scene)\s*:\s*", "", chunk, flags=re.IGNORECASE)

        label = re.search(
            r"(?:\|\s*)?(?:on[- ]screen(?:\s+text)?|screen\s+text|text)\s*:\s*",
            chunk,
            re.IGNORECASE,
        )
        if label:
            visual = chunk[:label.start()].strip(" \t|—–-")
            on_screen = chunk[label.end():].strip()
        else:
            visual, on_screen = chunk.strip(), ""

        visual = re.sub(r"^[\s•*]+|[\s•*]+$", "", visual).strip()
        on_screen = re.sub(r"^[\s•*]+|[\s•*]+$", "", on_screen).strip()

        # Some saved versions repeated the combined visual/on-screen string in both
        # fields. Split it again here so the UI never displays duplicate copy.
        embedded = re.search(
            r"\s*\|\s*(?:on[- ]screen(?:\s+text)?|screen\s+text|text)\s*:\s*(.+)$",
            visual,
            re.IGNORECASE,
        )
        if embedded:
            visual = visual[:embedded.start()].strip(" \t|—–-")
            if not on_screen:
                on_screen = embedded.group(1).strip()
        # Never pass prompt fragments or long instructions to visible ticker copy.
        on_screen = re.split(r"\s*\|\s*", on_screen, maxsplit=1)[0]
        on_screen = re.sub(r"^['\"“”‘’]+|['\"“”‘’]+$", "", on_screen).strip()
        on_screen = re.sub(r"^(?:on[- ]screen(?:\s+text)?|screen\s+text|text)\s*:\s*", "", on_screen, flags=re.IGNORECASE)
        on_screen = re.sub(r"\s+", " ", on_screen).strip(" \t|—–-")
        if len(on_screen) > 64:
            on_screen = on_screen[:61].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"
        if not visual and not on_screen:
            return []

        parsed.append({
            "script_start_seconds": start,
            "script_end_seconds": explicit_end,
            "visual": visual or on_screen,
            "on_screen_text": on_screen,
        })

    legacy_start = (story_position - 1) * 24
    first_start = parsed[0]["script_start_seconds"]
    last_explicit_end = parsed[-1]["script_end_seconds"]
    legacy_format = first_start == legacy_start and (
        story_position > 1 or (
            last_explicit_end == 24
            and all(
                beat["script_end_seconds"] is not None
                and beat["script_end_seconds"] - beat["script_start_seconds"] == 8
                for beat in parsed
            )
        )
    )

    if legacy_format:
        plan_start = legacy_start
        plan_end = legacy_start + 24
    elif first_start == 0:
        plan_start = 0
        # Explicit ranges define the story plan end. For timestamp-only plans,
        # use the measured audio duration as the final boundary.
        plan_end = last_explicit_end if last_explicit_end is not None else max(
            parsed[-1]["script_start_seconds"] + 1,
            round(audio_duration),
        )
    else:
        return []

    if plan_end <= plan_start or plan_end - plan_start > 90:
        return []

    previous_end = plan_start
    beats = []
    for index, beat in enumerate(parsed):
        start = beat["script_start_seconds"]
        end = beat["script_end_seconds"]
        if end is None:
            end = (
                parsed[index + 1]["script_start_seconds"]
                if index + 1 < len(parsed)
                else plan_end
            )
        if start != previous_end or end <= start or start < plan_start or end > plan_end:
            return []
        beat["start_seconds"] = round(
            (start - plan_start) / (plan_end - plan_start) * audio_duration, 3
        )
        beat["end_seconds"] = round(
            (end - plan_start) / (plan_end - plan_start) * audio_duration, 3
        )
        previous_end = end
        beats.append(beat)

    if previous_end != plan_end:
        return []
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
        problems.append("No approved voiceover is available.")
    elif audio.status != "completed":
        problems.append(f"Voiceover status is {audio.status}.")
    elif not audio.is_approved:
        problems.append("Voiceover has not been approved.")
    elif not script_matches_audio:
        problems.append("Script changed after this voiceover was generated. Regenerate and approve the voiceover.")
    elif not audio_file_exists:
        problems.append("Approved voiceover file is missing from project storage.")

    duration = float(audio.duration_seconds or 0) if audio else 0
    visual_plan = parse_visual_plan(script.script_text, duration, story.position) if script and duration else []
    if script and not visual_plan:
        problems.append("Script visual plan could not be parsed. Check that each visual beat has a timestamp and visual description.")

    ready = not problems
    return {
        "position": story.position,
        "article_id": story.article_id,
        "title": article.title,
        "state": article.state,
        "geo_scope": (getattr(article, "geo_scope", None) or "unknown").lower(),
        "city": article.city,
        "district": article.district,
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

    approved_audio = {}
    for item in audios:
        if item.is_approved and item.status == "completed":
            approved_audio.setdefault(item.script_id, item)

    result = []
    for story in stories:
        script = scripts_by_article.get(story.article_id)
        audio = approved_audio.get(script.id) if script else None
        result.append(serialize_story(story, script, audio))

    ready_count = sum(1 for item in result if item["ready_for_video"])
    scopes = {item["geo_scope"] for item in result}
    if scopes and scopes <= {"national", "multi_state"}:
        edition_type = "national"
    elif scopes and scopes <= {"state", "local"}:
        edition_type = "state"
    else:
        edition_type = "mixed"
    return {
        "episode_id": episode.id,
        "edition_type": edition_type,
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


def _resolve_story_location(article, narration: str) -> dict:
    """Return defensible location metadata; never invent a fallback pin."""
    title = (article.title or "").lower()
    context = " ".join([title, article.summary or "", narration or ""]).lower()
    scope = (getattr(article, "geo_scope", None) or "unknown").lower()
    state = (article.state or "").strip()
    city = (article.city or article.district or "").strip()
    region = ""
    map_center = None

    if ("modi" in context or "prime minister" in context) and ("tribute" in context or "birth anniversary" in context):
        scope, state, city, region = "national", "", "INDIA", "INDIA"
    elif "srinagar" in context and "leh" in context:
        state, city, region = "Jammu and Kashmir", "Srinagar–Leh corridor", "J&K & LADAKH"
        map_center = {"lat": 34.25, "lng": 76.9}
        if scope == "unknown":
            scope = "local"
    elif "delhi" in title and ("pollution" in context or "parliament" in context):
        state, city, region = "Delhi", "New Delhi", "NORTHERN INDIA"
        if scope == "unknown":
            scope = "local"

    if scope in {"national", "multi_state"}:
        return {"geo_scope": scope, "state": "", "city": "INDIA" if scope == "national" else "", "region": "INDIA", "map_center": None}

    if state and not region:
        value = state.lower()
        if any(name in value for name in ("jammu", "kashmir", "ladakh", "delhi", "punjab", "haryana", "rajasthan", "himachal", "uttarakhand", "uttar pradesh")):
            region = "NORTHERN INDIA"
        elif any(name in value for name in ("maharashtra", "goa", "gujarat")):
            region = "WESTERN INDIA"
        elif any(name in value for name in ("west bengal", "bihar", "jharkhand", "odisha", "assam", "sikkim", "arunachal", "manipur", "meghalaya", "mizoram", "nagaland", "tripura")):
            region = "EASTERN INDIA"
        elif any(name in value for name in ("kerala", "tamil nadu", "karnataka", "telangana", "andhra", "puducherry")):
            region = "SOUTHERN INDIA"

    confirmed = bool(state and not any(token in state.lower() for token in ("unconfirmed", "unknown", "not specified")))
    return {"geo_scope": scope, "state": state if confirmed else "", "city": city if confirmed else "", "region": region if confirmed else "", "map_center": map_center}


def _render_job_payload(episode_id: int, db: Session, render_id: int) -> dict:
    manifest = get_video_manifest(episode_id, db)
    if not manifest["all_ready"]:
        raise HTTPException(status_code=422, detail="All five stories must have a current script and approved voiceover before rendering.")

    stories = (
        db.query(EpisodeStory)
        .filter(EpisodeStory.episode_id == episode_id)
        .order_by(EpisodeStory.position)
        .all()
    )
    scripts = db.query(StoryScript).filter(StoryScript.episode_id == episode_id).all()
    scripts_by_article = {item.article_id: item for item in scripts}
    script_ids = [item.id for item in scripts]
    audios = (
        db.query(StoryAudio)
        .filter(StoryAudio.episode_id == episode_id, StoryAudio.script_id.in_(script_ids))
        .order_by(StoryAudio.version.desc())
        .all()
    )
    approved = {}
    for item in audios:
        if item.is_approved and item.status == "completed":
            approved.setdefault(item.script_id, item)

    REMOTION_ASSETS.mkdir(parents=True, exist_ok=True)
    render_stories = []
    for story in stories:
        script = scripts_by_article[story.article_id]
        audio = approved.get(script.id)
        if not audio:
            raise HTTPException(status_code=409, detail=f"Story {story.position} lost its approved voiceover.")
        narration = extract_voiceover(script.script_text)
        digest = hashlib.sha256(narration.encode("utf-8")).hexdigest()
        if digest != audio.script_hash:
            raise HTTPException(status_code=409, detail=f"Story {story.position} script no longer matches its approved voiceover.")
        source_audio = BACKEND_DIR / audio.audio_path
        if not source_audio.is_file():
            raise HTTPException(status_code=404, detail=f"Story {story.position} approved WAV is missing.")
        asset_name = f"episode_{episode_id}_render_{render_id}_story_{story.position}.wav"
        shutil.copy2(source_audio, REMOTION_ASSETS / asset_name)
        beats = parse_visual_plan(script.script_text, float(audio.duration_seconds or 0), story.position)
        if not beats:
            raise HTTPException(status_code=422, detail=f"Story {story.position} has an invalid visual timeline.")
        location = _resolve_story_location(story.article, narration)
        render_stories.append({
            "position": story.position,
            "title": story.article.title,
            **location,
            "source": story.article.source or "PUBLIC NEWS BRIEF",
            "summary": story.article.summary or "",
            "published_at": story.article.published_at.isoformat() if story.article.published_at else None,
            "narration": narration,
            "audio_src": f"render-assets/{asset_name}",
            "duration_seconds": float(audio.duration_seconds),
            "beats": beats,
            "script_id": script.id,
            "audio_id": audio.id,
            "article_id": story.article_id,
        })
    total_duration = sum(item["duration_seconds"] for item in render_stories)
    episode = db.query(Episode).filter(Episode.id == episode_id).first()
    return {
        "episode_id": episode_id,
        "render_id": render_id,
        "title": "Publicnewsbrief.com",
        "episode_date": episode.edition_date.strftime("%d %B %Y"),
        "edition_type": manifest["edition_type"],
        "width": 1080,
        "height": 1920,
        "fps": 30,
        "stories": render_stories,
        "total_duration_seconds": total_duration + 3.2 + 6.5,
        "narration_duration_seconds": total_duration,
        "intro_duration_seconds": 3.2,
        "outro_duration_seconds": 6.5,
    }


def _run_render(render_id: int, episode_id: int):
    db = SessionLocalForVideo()
    asset_names = []
    try:
        job = db.query(VideoRender).filter(VideoRender.id == render_id).first()
        if not job:
            return
        job.status = "rendering"
        job.started_at = datetime.utcnow()
        db.commit()

        payload = _render_job_payload(episode_id, db, render_id)
        asset_names = [story["audio_src"].split("/", 1)[1] for story in payload["stories"]]
        RENDER_ROOT.mkdir(parents=True, exist_ok=True)
        job_dir = RENDER_ROOT / f"episode_{episode_id}" / f"render_{render_id}"
        job_dir.mkdir(parents=True, exist_ok=True)
        props_path = job_dir / "props.json"
        output_path = job_dir / f"publicnewsbrief_episode_{episode_id}.mp4"
        props_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

        npm = "npm.cmd" if os.name == "nt" else "npm"
        command = [
            npm, "exec", "--", "remotion", "render",
            "src/remotion/index.jsx", "PublicNewsEpisode", str(output_path),
            f"--props={props_path}", "--codec=h264", "--crf=18",
            "--pixel-format=yuv420p", "--concurrency=2",
        ]
        if os.name == "nt":
            command = subprocess.list2cmdline(command)
        completed = subprocess.run(
            command, cwd=FRONTEND_DIR, capture_output=True, text=True,
            timeout=3600, check=False, shell=(os.name == "nt"),
        )
        if completed.returncode != 0 or not output_path.is_file():
            detail = (completed.stderr or completed.stdout or "Remotion render failed.")[-12000:]
            raise RuntimeError(detail)

        job = db.query(VideoRender).filter(VideoRender.id == render_id).first()
        job.output_path = str(output_path.relative_to(BACKEND_DIR)).replace("\\", "/")
        job.file_size_bytes = output_path.stat().st_size
        job.duration_seconds = payload["total_duration_seconds"]
        job.status = "completed"
        job.completed_at = datetime.utcnow()
        job.error_message = None
        db.commit()
    except Exception as error:
        db.rollback()
        job = db.query(VideoRender).filter(VideoRender.id == render_id).first()
        if job:
            job.status = "failed"
            job.error_message = str(error)[-12000:]
            job.completed_at = datetime.utcnow()
            db.commit()
    finally:
        for asset in REMOTION_ASSETS.glob(f"episode_{episode_id}_render_{render_id}_story_*.wav"):
            if asset.exists():
                asset.unlink()
        db.close()


from app.database import SessionLocal as SessionLocalForVideo


@router.post("/episode/{episode_id}/render", status_code=202)
def start_episode_render(
    episode_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_database),
):
    episode = db.query(Episode).filter(Episode.id == episode_id).first()
    if not episode:
        raise HTTPException(status_code=404, detail="Episode not found.")
    manifest = get_video_manifest(episode_id, db)
    if not manifest["all_ready"]:
        raise HTTPException(status_code=422, detail="All five stories must be ready before rendering.")
    active = db.query(VideoRender).filter(
        VideoRender.episode_id == episode_id,
        VideoRender.status.in_(["queued", "rendering"]),
    ).first()
    if active:
        return {"render_id": active.id, "status": active.status, "message": "A render is already in progress."}
    job = VideoRender(episode_id=episode_id, status="queued")
    db.add(job)
    db.commit()
    db.refresh(job)
    background_tasks.add_task(_run_render, job.id, episode_id)
    return {"render_id": job.id, "status": job.status, "message": "Video render queued. Approved voiceovers will be reused."}


@router.get("/renders/{render_id}")
def get_render_status(render_id: int, db: Session = Depends(get_database)):
    job = db.query(VideoRender).filter(VideoRender.id == render_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Render job not found.")
    return {
        "render_id": job.id,
        "episode_id": job.episode_id,
        "status": job.status,
        "duration_seconds": job.duration_seconds,
        "file_size_bytes": job.file_size_bytes,
        "error_message": job.error_message,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "completed_at": job.completed_at.isoformat() if job.completed_at else None,
        "download_url": f"/video/renders/{job.id}/download" if job.status == "completed" else None,
    }


@router.get("/renders/{render_id}/download")
def download_render(render_id: int, db: Session = Depends(get_database)):
    job = db.query(VideoRender).filter(VideoRender.id == render_id).first()
    if not job or job.status != "completed" or not job.output_path:
        raise HTTPException(status_code=404, detail="Completed MP4 is not available.")
    output = BACKEND_DIR / job.output_path
    if not output.is_file():
        raise HTTPException(status_code=404, detail="Rendered MP4 file is missing from storage.")
    return FileResponse(
        output, media_type="video/mp4",
        filename=f"publicnewsbrief_episode_{job.episode_id}.mp4",
    )
