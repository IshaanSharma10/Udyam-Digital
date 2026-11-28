from fastapi import APIRouter, HTTPException

from core.engine import Profile
from app.schemas import CustomizeQuoteRequest, QuoteRequest
from app.services.emi import emi_options
from app.services.quotes import customize_quote, get_quote, make_quote

router = APIRouter(prefix="/api/quote", tags=["quote"])


@router.post("")
def quote(req: QuoteRequest):
    try:
        profile = Profile(**req.profile.model_dump())
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"invalid profile: {e}")
    return make_quote(profile)


@router.post("/customize")
def customize(req: CustomizeQuoteRequest):
    result = customize_quote(req.quote_id, req.remove_item_ids)
    if result is None:
        raise HTTPException(status_code=400, detail="unknown quote_id")
    return result


@router.get("/{quote_id}/emi-options")
def quote_emi_options(quote_id: str):
    quote = get_quote(quote_id)
    if quote is None:
        raise HTTPException(status_code=400, detail="unknown quote_id")
    return emi_options(quote)
