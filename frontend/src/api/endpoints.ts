import { get, post, postForm } from "./client";
import type {
  AdvisorResponse, Quote, Profile, KycResult, Order, StalledLead, Insights, SimulateResult,
  FullStoryResponse, FullStoryErrorResponse, RetentionOffer, PausedOrderRow, SeasonalBoost,
  PublicStats, EmiOptions, AddSiteOffer,
} from "./types";

export const advisorNext = (
  answers: Record<string, unknown>,
  text?: string,
  lang?: string,
  slotAttempts?: Record<string, number>,
  skippedSlots?: string[],
) =>
  post<AdvisorResponse>("/api/advisor/next", {
    answers, text, lang,
    slot_attempts: slotAttempts ?? {},
    skipped_slots: skippedSlots ?? [],
  });

export const advisorExplain = (quote_id: string, lang?: string) =>
  post<{ explanation: string; llm_used: boolean; translated: boolean }>("/api/advisor/explain", { quote_id, lang });

export const getQuote = (profile: Profile) =>
  post<Quote>("/api/quote", { profile });

export const customizeQuote = (quote_id: string, remove_item_ids: string[]) =>
  post<Quote>("/api/quote/customize", { quote_id, remove_item_ids });

export const getEmiOptions = (quote_id: string) =>
  get<EmiOptions>(`/api/quote/${quote_id}/emi-options`);

export const createConsent = (purpose: string, text: string, text_version = "v1") =>
  post<{ consent_id: string }>("/api/consent", { purpose, text, text_version });

export const uploadKyc = (consent_id: string, document_type: string, file: File) => {
  const form = new FormData();
  form.append("consent_id", consent_id);
  form.append("document_type", document_type);
  form.append("file", file);
  return postForm<KycResult>("/api/kyc/upload", form);
};

export const kycVerdict = (consent_id: string) => {
  const form = new FormData();
  form.append("consent_id", consent_id);
  return postForm<{ verdict: string; findings: KycResult["findings"] }>("/api/kyc/verdict", form);
};

export const kycSpecimen = (id: string) => get<KycResult>(`/api/kyc/specimen/${id}`);

const API_BASE = import.meta.env.VITE_API_BASE ?? "http://localhost:8000";
export const specimenFileUrl = (id: string, docType: string) =>
  `${API_BASE}/api/kyc/specimen/${id}/file/${docType}`;

export const createOrder = (
  quote_id: string, consent_id: string, kyc_verdict: string, setup_emi_months = 1, gstin?: string,
) =>
  post<Order>("/api/orders", { quote_id, consent_id, kyc_verdict, setup_emi_months, gstin: gstin || null });

export const getOrdersByGstin = (gstin: string) =>
  get<{ orders: Order[] }>(`/api/orders/by-gstin/${encodeURIComponent(gstin)}`);

export const payInstallment = (order_id: string) =>
  post<Order>(`/api/orders/${order_id}/pay-installment`);

export const getAddSiteOffer = (order_id: string) =>
  get<{ offer: AddSiteOffer | null }>(`/api/orders/${order_id}/add-site`);

export const applyAddSite = (order_id: string, additional_sites = 1) =>
  post<Order>(`/api/orders/${order_id}/add-site`, { additional_sites });

export const getOrder = (order_id: string) => get<Order>(`/api/orders/${order_id}`);

export const advanceOrder = (order_id: string) => post<Order>(`/api/orders/${order_id}/advance`);

export const requestCancel = (order_id: string) =>
  post<RetentionOffer>(`/api/orders/${order_id}/request-cancel`);

export const pauseOrder = (order_id: string, months: number, reason?: string) =>
  post<Order>(`/api/orders/${order_id}/pause`, { months, reason });

export const resumeOrder = (order_id: string) => post<Order>(`/api/orders/${order_id}/resume`);

export const cancelOrder = (order_id: string, reason?: string) =>
  post<Order>(`/api/orders/${order_id}/cancel`, { reason });

export const requestDowngrade = (order_id: string, note: string) =>
  post<Order>(`/api/orders/${order_id}/request-downgrade`, { note });

export const getSeasonalBoostOffer = (order_id: string) =>
  get<{ offer: SeasonalBoost | null }>(`/api/orders/${order_id}/seasonal-boost`);

export const applySeasonalBoost = (order_id: string) =>
  post<Order>(`/api/orders/${order_id}/seasonal-boost/apply`);

export const endSeasonalBoost = (order_id: string) =>
  post<Order>(`/api/orders/${order_id}/seasonal-boost/end`);

export const staffLeads = () => get<{ leads: StalledLead[] }>("/api/staff/leads");

export const staffPausedOrders = () => get<{ orders: PausedOrderRow[] }>("/api/staff/paused-orders");

export const staffInsights = () => get<Insights>("/api/staff/insights");

export const staffSimulate = (rates: Record<string, number>) =>
  post<SimulateResult>("/api/staff/simulate", rates);

export const fullStory = (gstin: string) =>
  post<FullStoryResponse | FullStoryErrorResponse>("/api/full-story", { gstin });

export const publicStats = () => get<PublicStats>("/api/public/stats");
