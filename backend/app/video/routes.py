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


def parse_visual_plan(script_text: str, audio_duration: float) -> list[dict]:
    if not script_text or audio_duration <= 0:
        return []

    section = re.search(
        r"VISUAL PLAN\s*:\s*(.*?)(?=\n\s*(?:SOURCE|EDITOR FLAG)\s*:|$)",
        script_text,
        re.IGNORECASE | re.DOTALL,
    )
    if not section:
        return []

    plan_text = section.group(1).strip()
    # Supported formats:
    # 0:24 — Visual description | On-screen: ...
    # 0:24-0:30 — Visual description | On-screen: ...
    # 00:24 – 00:30: Visual description
    timestamp_re = re.compile(
        r"(?m)^\s*(?:[-*•]\s*)?"
        r"(?P<start_min>\d{1,2}):(?P<start_sec>[0-5]\d)"
        r"(?:\s*[-–—]\s*(?P<end_min>\d{1,2}):(?P<end_sec>[0-5]\d))?"
        r"\s*(?:[—–:]\s*)?"
    )
    matches = list(timestamp_re.finditer(plan_text))
    if not matches:
        return []

    beats = []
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
            visual = chunk.strip()
            on_screen = ""

        visual = re.sub(r"^[\s•*]+|[\s•*]+$", "", visual)
        on_screen = re.sub(r"^[\s•*]+|[\s•*]+$", "", on_screen)
        if not visual and not on_screen:
            continue

        beats.append({
            "script_start_seconds": start,
            "script_end_seconds": explicit_end,
            "visual": visual or on_screen,
            "on_screen_text": on_screen,
        })

    if not beats:
        return []

    beats.sort(key=lambda item: item["script_start_seconds"])
    planned_start = beats[0]["script_start_seconds"]
    # For timestamp-only beats, the next timestamp marks the next scene start;
    # the final scene runs to the end of the measured voiceover.
    explicit_ends = [
        item["script_end_seconds"]
        for item in beats
        if item["script_end_seconds"] is not None
    ]
    last = beats[-1]
    if last["script_end_seconds"] is not None:
        inferred_final_end = last["script_end_seconds"]
    elif len(beats) > 1:
        # When the last beat has no explicit end, continue it for the
        # previous beat's interval. The final result is then scaled to WAV.
        inferred_final_end = last["script_start_seconds"] + (
            last["script_start_seconds"] - beats[-2]["script_start_seconds"]
        )
    else:
        inferred_final_end = last["script_start_seconds"] + 1

    planned_end = max(explicit_ends + [inferred_final_end])
    if planned_end <= planned_start:
        planned_end = planned_start + 1

    scale = audio_duration / (planned_end - planned_start)
    for index, beat in enumerate(beats):
        start = beat["script_start_seconds"]
        end = beat["script_end_seconds"]
        if end is None:
            end = (
                beats[index + 1]["script_start_seconds"]
                if index + 1 < len(beats)
                else planned_end
            )
        # Clamp to the available planned interval and keep scenes sequential.
        scaled_start = (start - planned_start) * scale
        scaled_end = (end - planned_start) * scale
        beat["start_seconds"] = round(max(0.0, scaled_start), 3)
        beat["end_seconds"] = round(min(audio_duration, max(scaled_start, scaled_end)), 3)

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
    visual_plan = parse_visual_plan(script.script_text, duration) if script and duration else []
    if script and not visual_plan:
        problems.append("Script visual plan could not be parsed. Check that each visual beat has a timestamp and visual description.")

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
