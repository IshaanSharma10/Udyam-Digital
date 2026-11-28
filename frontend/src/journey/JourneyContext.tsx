import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import type { Quote, KycResult } from "../api/types";

export interface JourneyState {
  personaLabel?: string;
  answers: Record<string, unknown>;
  profile?: Record<string, unknown>;
  quote?: Quote;
  consentId?: string;
  kycResults: Record<string, KycResult>;
  kycVerdict?: string;
  orderId?: string;
  lang?: string;
  gstin?: string;
  // When kycResults was last written - NOT shown in the UI, only used to expire a long-stale KYC
  // check on reload (see KYC_TTL_MS below). A couple of the engine's own KYC checks are genuinely
  // time-sensitive (address proof / signatory ID expiry) - their verdict can silently flip from
  // what was actually checked to a stale false "fail" purely because enough real wall-clock time
  // passed while this browser tab stayed open, which doesn't affect anything else in this state
  // (answers, quote, profile are all still exactly as valid as when they were computed).
  kycCheckedAt?: number;
}

interface JourneyContextValue {
  state: JourneyState;
  setAnswers: (answers: Record<string, unknown>) => void;
  setProfile: (profile: Record<string, unknown>, personaLabel?: string) => void;
  setQuote: (quote: Quote) => void;
  setLang: (lang: string) => void;
  setGstin: (gstin: string) => void;
  setConsentId: (id: string) => void;
  setKycResult: (docType: string, result: KycResult) => void;
  setKycVerdict: (verdict: string) => void;
  setOrderId: (id: string) => void;
  reset: () => void;
}

const STORAGE_KEY = "udyam_journey";
const EMPTY_STATE: JourneyState = { answers: {}, kycResults: {} };

// A real customer finishes KYC in a couple of minutes; this only needs to be generous enough to
// survive a genuine pause (a judge/presenter switching tabs mid-demo), not long enough to let a
// browser tab left open for hours keep resurfacing a now-meaningless date-based rejection.
const KYC_TTL_MS = 30 * 60 * 1000;

function loadInitial(): JourneyState {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return EMPTY_STATE;
    const parsed: JourneyState = JSON.parse(raw);
    if (parsed.kycCheckedAt && Date.now() - parsed.kycCheckedAt > KYC_TTL_MS) {
      // Drop only the KYC-specific, time-sensitive part of the restored state - the advisor
      // answers, quote and profile are all still exactly as valid as when they were computed, no
      // matter how long the tab's been open, so there's no reason to lose that progress too.
      return { ...parsed, kycResults: {}, kycVerdict: undefined, kycCheckedAt: undefined };
    }
    return parsed;
  } catch {
    return EMPTY_STATE;
  }
}

const JourneyContext = createContext<JourneyContextValue | null>(null);

export function JourneyProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<JourneyState>(loadInitial);

  // Persisting is a side effect of state changing, not of the update call itself - this way
  // several setters called synchronously in the same handler (e.g. setProfile then setQuote)
  // each apply to the latest state instead of overwriting one another with a stale snapshot.
  useEffect(() => {
    try {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(state));
    } catch {
      /* ignore */
    }
  }, [state]);

  const value = useMemo<JourneyContextValue>(
    () => ({
      state,
      setAnswers: (answers) => setState((s) => ({ ...s, answers })),
      setProfile: (profile, personaLabel) => setState((s) => ({ ...s, profile, personaLabel })),
      setQuote: (quote) => setState((s) => ({ ...s, quote })),
      setLang: (lang) => setState((s) => ({ ...s, lang })),
      setGstin: (gstin) => setState((s) => ({ ...s, gstin })),
      setConsentId: (consentId) => setState((s) => ({ ...s, consentId })),
      setKycResult: (docType, result) =>
        setState((s) => ({ ...s, kycResults: { ...s.kycResults, [docType]: result }, kycCheckedAt: Date.now() })),
      setKycVerdict: (kycVerdict) => setState((s) => ({ ...s, kycVerdict, kycCheckedAt: Date.now() })),
      setOrderId: (orderId) => setState((s) => ({ ...s, orderId })),
      reset: () => setState(EMPTY_STATE),
    }),
    [state],
  );

  return <JourneyContext.Provider value={value}>{children}</JourneyContext.Provider>;
}

export function useJourney() {
  const ctx = useContext(JourneyContext);
  if (!ctx) throw new Error("useJourney must be used within JourneyProvider");
  return ctx;
}
