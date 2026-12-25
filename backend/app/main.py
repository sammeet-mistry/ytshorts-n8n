from fastapi import FastAPI
from sqlalchemy import inspect, text

from app.config import settings
from app.database import Base, engine
from app.database_migrations import migrate_episode_date_uniqueness

# Import every model before create_all so all application tables are registered.
from app.news.models import NewsArticle, Episode, EpisodeStory, StoryScript
from app.audio.models import StoryAudio
from app.video.models import VideoRender

# Register/create missing tables without dropping or recreating existing tables.
Base.metadata.create_all(bind=engine)

# This migration is intentionally SQLite-only; it safely no-ops on PostgreSQL.
migrate_episode_date_uniqueness(engine)


def migrate_news_location_columns():
    """Add location-classification columns to older databases, portably."""
    inspector = inspect(engine)
    if "news_articles" not in inspector.get_table_names():
        raise RuntimeError(
            "The news_articles table is missing after database initialization. "
            "Check DATABASE_URL and database permissions."
        )

    existing_columns = {
        column["name"] for column in inspector.get_columns("news_articles")
    }
    # TIMESTAMP is accepted by both PostgreSQL and SQLite. Existing columns
    # are left untouched; this migration only adds missing columns.
    additions = {
        "geo_scope": "VARCHAR(30) NOT NULL DEFAULT 'unknown'",
        "detected_states": "TEXT",
        "ai_state": "VARCHAR(100)",
        "location_status": "VARCHAR(30) NOT NULL DEFAULT 'pending'",
        "location_source": "VARCHAR(30)",
        "location_reviewed_at": "TIMESTAMP",
        "location_review_note": "TEXT",
    }

    with engine.begin() as connection:
        for column_name, column_type in additions.items():
            if column_name not in existing_columns:
                connection.execute(
                    text(
                        f"ALTER TABLE news_articles ADD COLUMN "
                        f"{column_name} {column_type}"
                    )
                )


migrate_news_location_columns()


app = FastAPI(
    title=settings.APP_NAME,
    description="Indian news discovery and video production backend",
    version="0.7.0",
)


# Allow the React frontend to communicate with FastAPI.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


# Register application routers.
app.include_router(ai_router)
app.include_router(news_router)
app.include_router(verification_router)
app.include_router(selection_router)
app.include_router(scripts_router)
app.include_router(trending_router)
app.include_router(trending_analytics_router)
app.include_router(location_router)
app.include_router(collection_router)
app.include_router(audio_router)
app.include_router(video_router)


@app.get("/")
def home():
    return {
        "application": settings.APP_NAME,
        "message": "Welcome to Publicnewsbrief.com",
        "status": "running",
        "version": "0.7.0",
    }


@app.get("/health")
def health():
    return {
        "backend": "online",
        "database": "connected",
        "ai_engine": "configured",
        "news_engine": "registered",
        "extraction_engine": "registered",
        "verification_engine": "registered",
        "editorial_selection_engine": "registered",
        "script_engine": "registered",
        "voiceover_engine": "registered",
        "video_render_engine": "registered",
    }
