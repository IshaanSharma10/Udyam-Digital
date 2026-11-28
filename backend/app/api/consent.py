from fastapi import APIRouter

from app.schemas import ConsentRequest
from app.services.consents import create_consent

router = APIRouter(prefix="/api/consent", tags=["consent"])


@router.post("")
def consent(req: ConsentRequest):
    consent_id = create_consent(req.purpose, req.text, req.text_version)
    return {"consent_id": consent_id}
