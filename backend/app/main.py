
from fastapi import FastAPI

from app.config import settings
from app.database import Base, engine

# AI module
from app.ai.routes import router as ai_router

# News module
from app.news.routes import router as news_router
from app.news.models import NewsArticle


# Initialize database tables
Base.metadata.create_all(bind=engine)


# Initialize FastAPI application
app = FastAPI(
    title=settings.APP_NAME,
    description="Indian news discovery and video production backend",
    version="0.3.0"
)


# Register API routers
app.include_router(ai_router)
app.include_router(news_router)


# Homepage endpoint
@app.get("/")
def home():
    return {
        "application": settings.APP_NAME,
        "message": "Welcome to India in 5 Stories",
        "status": "running",
        "version": "0.3.0"
    }


# Backend health check
@app.get("/health")
def health():
    return {
        "backend": "online",
        "database": "connected",
        "ai_engine": "configured",
        "news_engine": "registered"
    }
