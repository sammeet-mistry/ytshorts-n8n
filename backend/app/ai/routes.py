from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.ai.service import generate_response


router = APIRouter(prefix="/ai", tags=["AI Engine"])


class AIRequest(BaseModel):
    prompt: str


@router.post("/test")
def test_ai(request: AIRequest):

    try:
        result = generate_response(request.prompt)

        return {
            "model": "qwen3:4b",
            "status": "success",
            "response": result
        }

    except Exception as error:
        raise HTTPException(
            status_code=503,
            detail=str(error)
        )