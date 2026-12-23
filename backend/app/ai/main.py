from fastapi import FastAPI

from app.config import settings
from app.database import Base, engine
from app.ai.routes import router as ai_router


Base.metadata.create_all(bind=engine)

app = FastAPI(
    title=settings.APP_NAME,
    description="Indian news discovery and video production backend",
    version="0.2.0"
)


app.include_router(ai_router)


@app.get("/")
def home():
    return {
        "application": settings.APP_NAME,
        "message": "Welcome to Publicnewsbrief.com",
        "status": "running"
    }


@app.get("/health")
def health():
    return {
        "backend": "online",
        "database": "connected"
    }