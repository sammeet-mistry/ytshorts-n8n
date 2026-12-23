# ytshorts-n8n

Automated Indian news discovery, editorial scoring, event verification, story selection and script production for **India in 5 Stories / Publicnewsbrief**.

## Architecture

- **Frontend:** React + Vite dashboard in `frontend/`.
- **Backend:** FastAPI application in `backend/app/`.
- **Database:** SQLAlchemy models; SQLite is the default local database.
- **AI:** Local Ollama model configured with `OLLAMA_URL` and `OLLAMA_MODEL`.
- **Workflow:** RSS collection → extraction → 100-point scoring → event grouping / credibility checks → five-story selection → individual scripts.

## Local development

### Backend

Run from the `backend/` directory:

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

The API is available at `http://127.0.0.1:8000`; interactive API documentation is at `http://127.0.0.1:8000/docs`.

Create a local `.env` file when overriding defaults. Never commit secrets or API keys.

### Frontend

Run from the `frontend/` directory:

```bash
npm install
npm run dev
```

Set `VITE_API_BASE_URL` when the backend is not running at `http://127.0.0.1:8000`.

## Editorial workflow

1. Collect articles from configured feeds.
2. Extract event location, category, date and evidence. Failed model calls remain retryable; they are not marked completed.
3. Score each article out of 100 using the five weighted scoring dimensions.
4. Analyse event groups. Canonical articles that pass the source/title/URL credibility checks receive `auto_verified`; this means automated basic checks passed, **not** that independent multi-source corroboration has been proven.
5. Select up to five strong stories, one per Indian state, subject to freshness, evidence, confidence and duplicate checks. The system deliberately returns an insufficient-stories edition rather than adding weak filler.
6. Generate and edit one script per selected story.

## Useful API endpoints

- `POST /news/collect`
- `POST /news/score/all?batch_size=1`
- `GET /news/score/progress`
- `POST /news/score/stop`
- `POST /news/extract/all?batch_size=2`
- `GET /news/extract/progress`
- `POST /news/extract/stop`
- `POST /verification/analyze`
- `GET /verification/groups`
- `GET /verification/candidates`
- `POST /selection/episodes/generate`
- `POST /scripting/episodes/{episode_id}/generate`

Background progress is held in process memory. If the backend process restarts, the active run's progress state resets; persisted article results remain in the database.

## Repository hygiene

Keep virtual environments, local databases, environment files, build outputs and logs out of version control. Ignore rules do not remove files that are already tracked; those need a separate untracking/cleanup commit.

## Current limitations

- The verification engine performs deterministic event grouping and basic source-credibility checks. It does not independently fetch and fact-check every source.
- Story selection requires event-date evidence and strict freshness; incomplete extraction can correctly prevent an article from qualifying.
- Voice generation, scene generation, final video rendering and publishing are separate future production stages, not implied by the current news-to-script workflow.
