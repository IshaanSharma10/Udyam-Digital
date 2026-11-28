from fastapi import APIRouter

from app.schemas import FullStoryRequest
from app.services.full_story import full_story

router = APIRouter(prefix="/api", tags=["full-story"])


@router.post("/full-story")
def post_full_story(req: FullStoryRequest):
    return full_story(req.gstin)
