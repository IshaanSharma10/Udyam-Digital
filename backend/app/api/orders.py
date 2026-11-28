from fastapi import APIRouter, HTTPException

from app.schemas import CancelOrderRequest, DowngradeRequestIn, OrderRequest, PauseOrderRequest
from app.services import orders as orders_service
from app.services.consents import consent_exists
from app.services.kyc_service import forget_uploads
from app.services.quotes import get_quote

router = APIRouter(prefix="/api/orders", tags=["orders"])


@router.post("")
def create_order(req: OrderRequest):
    if not consent_exists(req.consent_id):
        raise HTTPException(status_code=400, detail="unknown consent_id")
    quote = get_quote(req.quote_id)
    if not quote:
        raise HTTPException(status_code=400, detail="unknown quote_id")
    order = orders_service.create_order(req.quote_id, req.consent_id, req.kyc_verdict, quote)
    forget_uploads(req.consent_id)  # KYC is done for this order - no reason to keep the raw images
    return order


@router.get("/{order_id}")
def get_order(order_id: str):
    order = orders_service.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="unknown order_id")
    return order


@router.post("/{order_id}/advance")
def advance(order_id: str):
    order = orders_service.advance_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="unknown order_id")
    return order


@router.post("/{order_id}/request-cancel")
def request_cancel(order_id: str):
    offer = orders_service.retention_offer(order_id)
    if offer is None:
        raise HTTPException(status_code=404, detail="unknown order_id")
    return offer


@router.post("/{order_id}/pause")
def pause(order_id: str, req: PauseOrderRequest):
    order = orders_service.pause_order(order_id, req.months, req.reason)
    if not order:
        raise HTTPException(status_code=400, detail="order can't be paused - it must be active and already activated")
    return order


@router.post("/{order_id}/resume")
def resume(order_id: str):
    order = orders_service.resume_order(order_id)
    if not order:
        raise HTTPException(status_code=400, detail="order isn't currently paused")
    return order


@router.post("/{order_id}/cancel")
def cancel(order_id: str, req: CancelOrderRequest):
    order = orders_service.cancel_order(order_id, req.reason)
    if not order:
        raise HTTPException(status_code=400, detail="order is already cancelled or doesn't exist")
    return order


@router.post("/{order_id}/request-downgrade")
def request_downgrade(order_id: str, req: DowngradeRequestIn):
    order = orders_service.log_downgrade_request(order_id, req.note)
    if not order:
        raise HTTPException(status_code=404, detail="unknown order_id")
    return order


@router.get("/{order_id}/seasonal-boost")
def seasonal_boost_offer(order_id: str):
    order = orders_service.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="unknown order_id")
    return {"offer": orders_service.suggest_seasonal_boost(order_id)}


@router.post("/{order_id}/seasonal-boost/apply")
def apply_seasonal_boost(order_id: str):
    order = orders_service.apply_seasonal_boost(order_id)
    if not order:
        raise HTTPException(status_code=400, detail="no active seasonal boost available for this order")
    return order


@router.post("/{order_id}/seasonal-boost/end")
def end_seasonal_boost(order_id: str):
    order = orders_service.end_seasonal_boost(order_id)
    if not order:
        raise HTTPException(status_code=400, detail="no active seasonal boost to end")
    return order
