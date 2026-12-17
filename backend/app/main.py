from fastapi import FastAPI

from app.config import settings
from app.database import Base, engine


Base.metadata.create_all(bind=engine)

app = FastAPI(
    title=settings.APP_NAME,
    description="Automated Indian news video production system",
    version="0.1.0"
)


@app.get("/")
def home():

    return {
        "application": settings.APP_NAME,
        "status": "running",
        "version": "0.1.0"
    }


@app.get("/health")
def health():

    return {
        "backend": "online",
        "database": "initialized"
    }