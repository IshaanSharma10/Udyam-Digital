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
}

interface JourneyContextValue {
  state: JourneyState;
  setAnswers: (answers: Record<string, unknown>) => void;
  setProfile: (profile: Record<string, unknown>, personaLabel?: string) => void;
  setQuote: (quote: Quote) => void;
  setLang: (lang: string) => void;
  setConsentId: (id: string) => void;
  setKycResult: (docType: string, result: KycResult) => void;
  setKycVerdict: (verdict: string) => void;
  setOrderId: (id: string) => void;
  reset: () => void;
}

const STORAGE_KEY = "udyam_journey";
const EMPTY_STATE: JourneyState = { answers: {}, kycResults: {} };

function loadInitial(): JourneyState {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    if (raw) return JSON.parse(raw);
  } catch {
    /* ignore */
  }
  return EMPTY_STATE;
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
      setConsentId: (consentId) => setState((s) => ({ ...s, consentId })),
      setKycResult: (docType, result) =>
        setState((s) => ({ ...s, kycResults: { ...s.kycResults, [docType]: result } })),
      setKycVerdict: (kycVerdict) => setState((s) => ({ ...s, kycVerdict })),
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
