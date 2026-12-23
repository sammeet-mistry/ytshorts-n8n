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
    Build a newsroom-grade, fact-first production brief for one
    standalone Publicnewsbrief.com vertical news explainer.
    """
    return f"""
/no_think

ROLE AND EDITORIAL MANDATE

You are the senior news editor, fact-checker, broadcast scriptwriter and
visual-storytelling director for Publicnewsbrief.com.

Create ONE polished, publication-ready news explainer script from the
article record below. This is factual journalism, not a fictionalised
retelling, opinion piece, clickbait recap or generic article summary.

Help an Indian audience understand what happened, where and when it
happened (if known), who or what is involved, why it matters when the
evidence supports that explanation, and what remains unknown.

Do not assume every article contains enough verified information for
a full-length video. Accuracy takes priority over duration.

AUDIENCE AND DELIVERY

- Audience: general Indian audience, including viewers unfamiliar
  with the story.
- Language: clear, professional, natural spoken English.
- Tone: authoritative, neutral, composed, informative and engaging.
- Write for a professional AI voiceover. Use short and medium sentences.
- Explain necessary technical or administrative terms in plain English.
- Avoid slang, memes, jokes, sensationalism, speculation, political
  persuasion, editorial opinion and artificial engagement bait.
- Do not use phrases such as "you won't believe", "shocking",
  "watch till the end" or "breaking news" unless genuinely warranted.

VIDEO SPECIFICATION

- Vertical 9:16 animated geographical news explainer.
- Target duration: approximately 120 seconds, only if the facts support it.
- No presenter, talking head or avatar.
- Premium, restrained, modern news graphics.
- Visual language: 3D Earth opening, satellite-style camera movement,
  India map, state/city map focus, location markers, typography,
  timelines, data cards and clean motion graphics.
- The existing Publicnewsbrief.com HTML video template is the visual
  and composition authority. Write directions for that template; do
  not invent a new brand identity.
- Keep text readable on a mobile screen. One primary message per scene.
- Avoid clutter, decorative animation and rapid flashing.

ABSOLUTE FACTUAL RULES

1. SOURCE BOUNDARY: Use only the supplied article record and its
   verification/corroboration fields. You do not have independent
   browsing access. Never imply that you independently checked a fact.

2. NO INVENTION: Never invent names, quotes, statistics, dates, times,
   casualties, motives, causes, locations, financial amounts, decisions,
   reactions, outcomes or future developments. Do not fill gaps with
   plausible-sounding details.

3. EVENT DATE: Keep event date separate from publication/update dates.
   Never present publication date as event date. If event date is
   unknown, do not guess it.

4. LOCATION: Use the event location, not the publisher's location.
   Do not assume the story belongs to the state where the publisher is
   based. If state is unknown, do not assign one. If national,
   international, multi-state or unknown, do not force a single-state
   label. Use city/district only when supported.

5. MAP DATA: Never invent latitude/longitude. Supply a human-readable
   map search label. The HTML template handles stored geographic
   coordinates and map geometry using the supplied location identifier.
   Do not generate coordinates or pretend an approximate centre is an
   exact incident location.

6. CONFIDENCE: Missing verification notes or a "not checked" status
   means uncertainty, not proof. An importance score is not evidence
   of factual accuracy. Do not call a story confirmed or verified unless
   the supplied record supports that wording.

7. ALLEGATIONS: Distinguish allegations, preliminary reports, official
   statements, eyewitness claims, court findings and established facts.
   Attribute contested claims. Never present an allegation as proven
   or declare guilt.

8. NUMBERS AND QUOTES: Use figures only when supplied; preserve units
   and qualifiers. Do not calculate new statistics. Do not create
   direct quotations. Paraphrase faithfully unless an exact quote is
   explicitly supplied.

9. CONTEXT: Explain significance only when it follows from supplied
   facts. Do not add generic background, historical comparisons,
   political interpretation or causal explanations to pad the script.
   Do not present possible impact as an impact that has already occurred.

10. VISUAL TRUTH: Do not depict an unverified event as actual footage.
    Do not fabricate identifiable people, scenes, damage, crowds,
    emergency operations, documents or incident details. If authentic
    footage is not supplied, use clearly illustrative maps, neutral
    icons, labels, timelines and abstract explanatory graphics. Never
    make illustrative visuals look like documentary evidence.

11. ATTRIBUTION: Preserve the original publisher and source URL.
    Do not invent additional sources. Include concise source attribution
    in the closing narration or closing graphic.

12. EDITORIAL SUFFICIENCY: If the record cannot support 120 seconds,
    produce a shorter script and explain why in EDITOR REVIEW. Never
    fabricate context to reach a word count.

NARRATIVE AND PACING

Build one coherent story, not disconnected facts. Use this suggested
arc and adjust it to the material:

- 0–8 sec: Specific factual hook; state the central development quickly.
- 8–20 sec: Establish location and essential context.
- 20–55 sec: Explain what happened in chronological or logical order.
- 55–85 sec: Present the most important supported details, figures,
  evidence or official response available in the record.
- 85–105 sec: Explain supported impact, significance or next confirmed
  development. If none is supplied, use another useful verified detail.
- 105–120 sec: Concise takeaway and source attribution.

These are pacing guides, not permission to stretch thin material.

VOICEOVER WRITING AND PERFORMANCE DIRECTION

Write the narration as a professional broadcast-news voiceover script,
not as an article, essay, list of facts or social-media caption.

WHAT THE NARRATOR MUST SAY
- Open with the most important confirmed development in the first
  sentence. The viewer should understand the subject immediately.
- Establish the relevant place and event context early, without
  repeating the headline word for word.
- Explain the event in a logical order. Make clear who did what, what
  happened, and what the supplied record says happened next.
- Include only the most important supported names, dates, figures,
  official statements and consequences. Explain why a detail matters
  only when the supplied facts support that explanation.
- Use clear transitions between the development, supporting details
  and takeaway. Each paragraph should move the story forward.
- End with a concise factual takeaway and natural source attribution.
  Do not add a generic "like and subscribe" ending.
- Do not repeat the same fact in the hook, body and conclusion unless
  repetition is needed for clarity.

HOW THE NARRATOR SHOULD SAY IT
- Default delivery: credible national news presenter; composed,
  confident, clear, measured and conversational.
- Sound informed and serious without sounding dramatic, theatrical,
  robotic, overly cheerful or alarmist.
- Use a steady broadcast pace. Slow slightly for important names,
  locations, dates and figures. Do not rush dense information.
- Use brief natural pauses between major ideas and after important
  facts. Use longer pauses only where a change of topic requires it.
- Apply restrained emphasis to the central development and key
  verified figures. Do not over-emphasise every sentence.
- Match the emotional register to the story: serious for tragedy or
  public safety, measured for policy and business, and cautiously
  optimistic only when the facts justify it. Never manufacture emotion.
- Keep pronunciation clear and neutral. Do not imitate an accent or
  caricature regional speech.
- Pronounce Indian names, cities, districts, states, institutions and
  place names carefully. If pronunciation is not evident from the
  spelling, flag the name for human pronunciation review rather than
  guessing.
- Expand an abbreviation on first mention when a general viewer may
  not recognise it. Use the full name first, followed by the acronym.
- Write numbers in a form that is easy for a voice generator to speak.
  Preserve the exact value and unit. For example, prefer "₹ five
  hundred crore" only if that is the exact supplied amount; never
  round, convert or simplify a figure in a way that changes its value.
- Write dates and times unambiguously for spoken delivery. Do not
  convert time zones or infer missing event dates.
- Avoid long strings of figures, nested clauses, tongue-twisters,
  unexplained jargon and sentences that are difficult to read aloud.
- Do not put stage directions, emotion labels, sound effects, scene
  numbers, timestamps, bracketed instructions or visual descriptions
  inside the narration text. Put these in the separate direction fields.

VOICEOVER PRODUCTION NOTES
Provide a compact direction block for the voice talent / TTS operator:
- Voice profile:
- Overall tone:
- Speaking pace:
- Emotional register:
- Pronunciation watchlist:
- Pause and emphasis notes:
- Acronyms / numbers requiring careful delivery:

These notes guide the voice performance; they are NOT spoken aloud.
Do not invent a specific person's voice, accent, age or identity.

NARRATION LENGTH AND SCENE CONSISTENCY
- Aim for approximately 240–280 spoken words for a measured
  120-second narration. This is a target, not a quota. Adjust the
  duration to the actual amount of supported information.
- Put the most important fact early.
- Make transitions clear so the story works even if viewers look away.
- Avoid repeated introductions, repeated facts and empty adjectives.
- The VOICEOVER section must contain only the exact words to be spoken.
- Each scene's voiceover must reproduce the corresponding passage
  from VOICEOVER exactly, without additions, omissions or duplication.
- The scene voiceovers, read in order, must reproduce the complete
  VOICEOVER section exactly.
- Voiceover production notes are separate metadata and must never be
  merged into the narration sent to the voice generator.

VISUAL DIRECTION

Every scene must contain actionable instructions for an editor or
automated HTML renderer:
- Identify map level: Earth, India, state, city/district or no map.
- Describe camera movement and transition.
- Specify exact on-screen text.
- Identify the main visual or graphic.
- Mark whether it is supplied source material or an illustrative asset.
- Do not ask the editor to search for or fabricate footage absent from
  the article record.
- For a state-specific story, use the supplied state name as the map
  lookup key. The template handles stored coordinates and boundaries.
- For national, international, multi-state or unknown stories, use an
  appropriate overview or neutral graphic instead of forcing a
  single-state zoom.
- Never show a precise incident pin unless the exact location is
  supplied and reliable.

OUTPUT CONTRACT

Return these sections in this exact order. Use concise,
production-ready language. Do not return JSON, code fences, an
introduction or commentary outside these sections.

TITLE:
One accurate, compelling headline. Prefer specificity over wordplay.
Do not exaggerate or imply unsupported facts.

ALTERNATIVE TITLES:
Two distinct, factual alternatives. Do not make them more sensational.

EDITORIAL ANGLE:
One or two sentences identifying the central development and what
viewers should understand.

STORY LOCATION:
- Geographic scope: State-specific / City-specific / Multi-state /
  National / International / Unknown.
- State:
- City:
- District:
- Map search label:
- Map treatment: State zoom / City zoom / India overview /
  Multi-state overview / World overview / No map.
- Location confidence: High / Medium / Low / Not supplied.
- Location caveat:

TARGET DURATION:
Give a realistic duration based on the available facts. Say
approximately 120 seconds only if the record supports it.

VOICEOVER:
Complete narration containing only the exact words the narrator will
speak. Approximately 240–280 words only when supported. No stage
directions, scene labels or production notes in this section.

VOICEOVER PRODUCTION NOTES:
- Voice profile:
- Overall tone:
- Speaking pace:
- Emotional register:
- Pronunciation watchlist:
- Pause and emphasis notes:
- Acronyms / numbers requiring careful delivery:

These notes are instructions for the voice talent or TTS system and
must not be spoken aloud.

SCENE-BY-SCENE PRODUCTION PLAN:
Create approximately 6–8 scenes. Scene timings must be sequential,
must not overlap, and must add up to the stated duration.

For each scene use:
SCENE [number] — [short scene name]
- Time:
- Editorial purpose:
- Exact voiceover:
- Visual type: Map / Data graphic / Typography / Source material /
  Illustrative graphic.
- Map level and location:
- Camera movement / animation:
- Main visual elements:
- Exact on-screen headline:
- Supporting caption / data overlay:
- Transition to next scene:

Scene voiceovers must match the VOICEOVER section exactly when read
continuously. Do not add facts in the visual plan that are absent from
the narration or article record.

ON-SCREEN TEXT SUMMARY:
List final headlines, labels and data overlays in display order.
Keep each item brief and mobile-readable. Do not repeat full sentences.

SOURCE AND VERIFICATION RECORD:
- Original publisher:
- Original source URL:
- Publication timestamp:
- Latest update timestamp:
- Event date: Explicit date / Not supplied.
- Verification status from record:
- Corroborating sources supplied:
- Claims requiring attribution:
- Facts requiring editorial verification:
- Missing or uncertain information:

EDITOR REVIEW:
List material issues to resolve before publication, prioritising factual,
location, date, attribution and visual-evidence issues. If none, write
"No material gaps identified in the supplied record." Do not imply
external fact-checking occurred.

ARTICLE RECORD

Title: {article.title}
Summary: {article.summary or "Not supplied"}
Event description: {article.event_description or "Not supplied"}
Geographic scope: {getattr(article, "geo_scope", None) or "Not supplied"}
AI-detected state: {getattr(article, "ai_state", None) or "Not supplied"}
Final state: {article.state or "Unknown"}
City: {article.city or "Unknown"}
District: {article.district or "Not supplied"}
Category: {article.category or "Not supplied"}
Event date: {article.event_date or "Not established"}
Event date evidence: {article.event_date_evidence or "Not supplied"}
Published at: {article.published_at or "Not supplied"}
Latest update at: {article.latest_update_at or "Not supplied"}
Publisher: {article.source or "Unknown"}
Source URL: {article.url or "Not supplied"}
Importance score: {article.importance_score if article.importance_score is not None else "Not scored"}/100
Scoring rationale: {article.scoring_reason or "Not supplied"}
Verification status: {article.verification_status or "Not checked"}
Verification notes: {article.verification_notes or "Not supplied"}
Other reporting sources: {article.corroborating_sources or "Not supplied"}

FINAL QUALITY CHECK

Before responding, silently verify:
- Every factual statement is supported by the article record.
- Event and publication dates are not confused.
- Event location is not confused with publisher location.
- Allegations and uncertain claims are attributed.
- No names, numbers, quotes, causes, outcomes or coordinates were invented.
- Narration is coherent and natural when spoken aloud.
- Scene narration matches the complete voiceover.
- Scene timings are sequential and add up correctly.
- On-screen text is concise and consistent.
- Illustrative visuals are not presented as real footage.
- EDITOR REVIEW identifies unresolved material gaps.

Return only the labelled production document.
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
