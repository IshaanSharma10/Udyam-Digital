from fastapi import APIRouter, Depends

from app.schemas import SimulateRequest
from app.security import require_staff
from app.services.insights_service import get_insights
from app.services.leads_service import stalled_leads
from app.services.orders import paused_orders
from app.services.simulate import simulate

router = APIRouter(prefix="/api/staff", tags=["staff"], dependencies=[Depends(require_staff)])


@router.get("/leads")
def leads():
    return {"leads": stalled_leads()}


@router.get("/paused-orders")
def paused():
    return {"orders": paused_orders()}


@router.get("/insights")
def insights():
    return get_insights()


@router.post("/simulate")
def run_simulate(req: SimulateRequest):
    return simulate(
        contact=req.contact,
        visits=req.visits,
        quote=req.quote,
        price=req.price,
        paperwork=req.paperwork,
        install_and_payment=req.install_and_payment,
        cost_per_lead_cut=req.cost_per_lead_cut,
    )
