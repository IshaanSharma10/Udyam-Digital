from typing import Optional

from pydantic import BaseModel, Field


class AdvisorNextRequest(BaseModel):
    answers: dict = Field(default_factory=dict)
    text: Optional[str] = None
    lang: Optional[str] = "en"


class ExplainRequest(BaseModel):
    quote_id: str
    lang: Optional[str] = "en"


class ProfileIn(BaseModel):
    business_type: str = ""
    segment: str = "prof"
    employees: int = 5
    sites: int = 1
    city: str = ""
    city_tier: int = 1
    has_gstin: bool = True
    budget_inr: Optional[float] = None
    fibre_feasible: bool = True
    devices: int = 0


class QuoteRequest(BaseModel):
    profile: ProfileIn


class CustomizeQuoteRequest(BaseModel):
    quote_id: str
    remove_item_ids: list[str] = Field(default_factory=list)


class FullStoryRequest(BaseModel):
    gstin: str


class ConsentRequest(BaseModel):
    purpose: str
    text: str
    text_version: str = "v1"


class OrderRequest(BaseModel):
    quote_id: str
    consent_id: str
    kyc_verdict: str


class PauseOrderRequest(BaseModel):
    months: int = 1
    reason: Optional[str] = None


class CancelOrderRequest(BaseModel):
    reason: Optional[str] = None


class DowngradeRequestIn(BaseModel):
    note: str


class SimulateRequest(BaseModel):
    contact: float = 0.05
    visits: float = 0.15
    quote: float = 0.20
    price: float = 0.03
    paperwork: float = 0.35
    install_and_payment: float = 0.25
    cost_per_lead_cut: float = 0.25
