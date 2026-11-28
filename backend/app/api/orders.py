from fastapi import APIRouter, HTTPException

from app.schemas import AddSiteRequest, CancelOrderRequest, DowngradeRequestIn, OrderRequest, PauseOrderRequest
from app.services import orders as orders_service
from app.services.consents import consent_exists
from app.services.kyc_service import combined_verdict, forget_uploads
from app.services.quotes import get_quote

router = APIRouter(prefix="/api/orders", tags=["orders"])


@router.post("")
def create_order(req: OrderRequest):
    if not consent_exists(req.consent_id):
        raise HTTPException(status_code=400, detail="unknown consent_id")
    quote = get_quote(req.quote_id)
    if not quote:
        raise HTTPException(status_code=400, detail="unknown quote_id")
    # Never trust the client's own claimed kyc_verdict alone - re-check against this consent's
    # actually-uploaded documents, the same way /api/kyc/verdict itself would, and refuse to place
    # an order a fresh check says should be rejected (regardless of what the request body claims).
    verdict = combined_verdict(req.consent_id)
    if verdict and verdict["verdict"] == "REJECT":
        raise HTTPException(status_code=400, detail="KYC was rejected for this consent; cannot place an order")
    order = orders_service.create_order(
        req.quote_id, req.consent_id, req.kyc_verdict, quote, req.setup_emi_months, req.gstin,
    )
    forget_uploads(req.consent_id)  # KYC is done for this order - no reason to keep the raw images
    return order


# Must be registered before "/{order_id}" below - otherwise FastAPI would try to match
# "by-gstin" itself as an order_id.
@router.get("/by-gstin/{gstin}")
def orders_by_gstin(gstin: str):
    return {"orders": orders_service.orders_for_gstin(gstin)}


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


@router.get("/{order_id}/add-site")
def add_site_offer(order_id: str, additional_sites: int = 1):
    order = orders_service.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="unknown order_id")
    return {"offer": orders_service.preview_add_site(order_id, additional_sites)}


@router.post("/{order_id}/add-site")
def apply_add_site(order_id: str, req: AddSiteRequest):
    order = orders_service.apply_add_site(order_id, req.additional_sites)
    if not order:
        raise HTTPException(status_code=400, detail="this order isn't eligible for adding a site")
    return order


@router.post("/{order_id}/pay-installment")
def pay_installment(order_id: str):
    order = orders_service.pay_next_installment(order_id)
    if not order:
        raise HTTPException(status_code=400, detail="no setup-fee installment left to pay on this order")
    return order
