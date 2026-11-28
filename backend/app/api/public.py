"""Deliberately public, unauthenticated endpoints - the customer-facing landing page's vanity
stats bar, which needs no staff access and exposes nothing beyond four aggregate numbers."""
from fastapi import APIRouter

from app.services.insights_service import public_headline_stats

router = APIRouter(prefix="/api/public", tags=["public"])


@router.get("/stats")
def stats():
    return public_headline_stats()
