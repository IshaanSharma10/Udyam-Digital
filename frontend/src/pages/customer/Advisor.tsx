import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import ProgressBar from "../../components/ProgressBar";
import { useJourney } from "../../journey/JourneyContext";
import { advisorNext } from "../../api/endpoints";
import { ApiError } from "../../api/client";
import { uiText } from "../../i18n/advisorUi";
import type { AdvisorQuestion } from "../../api/types";

type Bubble = { from: "bot" | "user"; text: string };

const LANGS: Array<{ code: string; label: string; speech: string }> = [
  { code: "en", label: "English", speech: "en-IN" },
  { code: "hi", label: "Hindi", speech: "hi-IN" },
  { code: "pa", label: "Punjabi", speech: "pa-IN" },
  { code: "mr", label: "Marathi", speech: "mr-IN" },
  { code: "gu", label: "Gujarati", speech: "gu-IN" },
  { code: "bn", label: "Bengali", speech: "bn-IN" },
  { code: "ta", label: "Tamil", speech: "ta-IN" },
  { code: "te", label: "Telugu", speech: "te-IN" },
  { code: "kn", label: "Kannada", speech: "kn-IN" },
  { code: "ml", label: "Malayalam", speech: "ml-IN" },
  { code: "or", label: "Odia", speech: "or-IN" },
];

function getSpeechRecognition(): (new () => SpeechRecognition) | null {
  const w = window as unknown as {
    SpeechRecognition?: new () => SpeechRecognition;
    webkitSpeechRecognition?: new () => SpeechRecognition;
  };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

export default function Advisor() {
  const nav = useNavigate();
  const { state, setAnswers, setProfile, setLang: setJourneyLang } = useJourney();
  const [answers, setLocalAnswers] = useState<Record<string, unknown>>(state.answers ?? {});
  const [bubbles, setBubbles] = useState<Bubble[]>([]);
  const [question, setQuestion] = useState<AdvisorQuestion | null>(null);
  const [typing, setTyping] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [freeText, setFreeText] = useState("");
  const [multiSelected, setMultiSelected] = useState<string[]>([]);
  const [cityName, setCityName] = useState("");
  const [cityTier, setCityTier] = useState<"1" | "2">("1");
  const [advisorMode, setAdvisorMode] = useState<string | null>(null);
  const [translationUnavailable, setTranslationUnavailable] = useState(false);
  const [lang, setLang] = useState(state.lang ?? "en");
  const [whatsappView, setWhatsappView] = useState(false);
  const [speakReplies, setSpeakReplies] = useState(false);
  const [recording, setRecording] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);
  const startedRef = useRef(false);
  const recognitionRef = useRef<SpeechRecognition | null>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [bubbles, question]);

  const speak = (text: string) => {
    if (!speakReplies || !("speechSynthesis" in window)) return;
    try {
      const utter = new SpeechSynthesisUtterance(text);
      utter.lang = LANGS.find((l) => l.code === lang)?.speech ?? "en-IN";
      window.speechSynthesis.cancel();
      window.speechSynthesis.speak(utter);
    } catch {
      /* ignore */
    }
  };

  const fetchNext = async (nextAnswers: Record<string, unknown>, text?: string) => {
    setTyping(true);
    setError(null);
    try {
      await new Promise((r) => setTimeout(r, 350));
      const res = await advisorNext(nextAnswers, text, lang);
      setTyping(false);
      setAdvisorMode(res.advisor_mode);
      if (res.answers) {
        setLocalAnswers(res.answers);
        setAnswers(res.answers);
      }
      if (res.clarification) {
        setBubbles((b) => [...b, { from: "bot", text: res.clarification! }]);
        speak(res.clarification);
        return;
      }
      if (res.done && res.profile) {
        setDone(true);
        setQuestion(null);
        setProfile(res.profile as unknown as Record<string, unknown>, state.personaLabel);
        const msg = uiText(lang, "thanksMsg");
        setBubbles((b) => [...b, { from: "bot", text: msg }]);
        speak(msg);
      } else if (res.question) {
        setQuestion(res.question);
        setBubbles((b) => [...b, { from: "bot", text: res.question!.text }]);
        speak(res.question.text);
        setTranslationUnavailable(lang !== "en" && res.translated === false);
      }
    } catch (e) {
      setTyping(false);
      setError(e instanceof ApiError ? e.message : "Something went wrong. Please try again.");
    }
  };

  useEffect(() => {
    if (startedRef.current) return;
    startedRef.current = true;
    fetchNext(answers);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Re-translate the question already on screen the moment the language changes, instead of
  // waiting for the next answer (which previously needed a page reload to show translated text) -
  // next_question(answers) is pure, so re-requesting it with the same answers is side-effect-free.
  const retranslate = async (newLang: string) => {
    if (!question) return;
    try {
      const res = await advisorNext(answers, undefined, newLang);
      if (res.question) {
        setQuestion(res.question);
        setBubbles((b) => {
          const lastBotIdx = [...b].map((x, i) => (x.from === "bot" ? i : -1)).filter((i) => i >= 0).pop();
          if (lastBotIdx === undefined) return b;
          const copy = [...b];
          copy[lastBotIdx] = { from: "bot", text: res.question!.text };
          return copy;
        });
        setTranslationUnavailable(newLang !== "en" && res.translated === false);
      }
    } catch {
      /* keep showing the previous text - the user can still answer in it */
    }
  };

  const submitAnswer = (key: string, value: unknown, label: string) => {
    const next = { ...answers, [key]: value };
    setLocalAnswers(next);
    setAnswers(next);
    setBubbles((b) => [...b, { from: "user", text: label }]);
    setFreeText("");
    setMultiSelected([]);
    fetchNext(next);
  };

  const submitFreeText = (text: string) => {
    if (!text.trim()) return;
    setBubbles((b) => [...b, { from: "user", text }]);
    setFreeText("");
    fetchNext(answers, text);
  };

  const startVoice = () => {
    const SR = getSpeechRecognition();
    if (!SR) {
      setError(uiText(lang, "voiceUnsupported"));
      return;
    }
    const recognition = new SR();
    recognition.lang = LANGS.find((l) => l.code === lang)?.speech ?? "en-IN";
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;
    recognition.onresult = (e: SpeechRecognitionEvent) => {
      const transcript = e.results[0]?.[0]?.transcript ?? "";
      if (transcript) submitFreeText(transcript);
    };
    recognition.onerror = () => setRecording(false);
    recognition.onend = () => setRecording(false);
    recognitionRef.current = recognition;
    setRecording(true);
    recognition.start();
  };

  const stopVoice = () => {
    recognitionRef.current?.stop();
    setRecording(false);
  };

  const renderInput = () => {
    if (!question) return null;
    if (question.type === "single") {
      return (
        <div className="stack">
          <div className="row">
            {question.options.map((o) => (
              <button key={o.value} className="chip" onClick={() => submitAnswer(question.key, o.value, o.label)}>
                {o.label}
              </button>
            ))}
          </div>
          <div className="row">
            <input
              className="field"
              style={{ maxWidth: 260 }}
              placeholder={uiText(lang, "orTypeOwn")}
              value={freeText}
              onChange={(e) => setFreeText(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && freeText) submitFreeText(freeText); }}
            />
            <button className="btn btn-secondary" disabled={!freeText} onClick={() => submitFreeText(freeText)}>
              {uiText(lang, "useThisAnswer")}
            </button>
          </div>
        </div>
      );
    }
    if (question.type === "number") {
      const n = Number(freeText);
      const isValidCount = freeText !== "" && Number.isFinite(n) && n >= 1 && Number.isInteger(n);
      return (
        <div className="stack">
          <div className="row">
            {question.options.map((o) => (
              <button key={o.value} className="chip" onClick={() => submitAnswer(question.key, o.value, o.label)}>
                {o.label}
              </button>
            ))}
          </div>
          <div className="row">
            <input
              className="field"
              style={{ maxWidth: 160 }}
              type="number"
              min={1}
              placeholder={uiText(lang, "exactNumber")}
              value={freeText}
              onChange={(e) => setFreeText(e.target.value)}
            />
            <button
              className="btn btn-secondary"
              disabled={!isValidCount}
              onClick={() => submitAnswer(question.key, freeText, freeText)}
            >
              {uiText(lang, "useThisNumber")}
            </button>
          </div>
          {freeText !== "" && !isValidCount && (
            <div className="muted" style={{ fontSize: 12 }}>{uiText(lang, "numberHint")}</div>
          )}
        </div>
      );
    }
    if (question.type === "city") {
      return (
        <div className="stack">
          <div className="row">
            <input
              className="field"
              style={{ maxWidth: 220 }}
              placeholder={uiText(lang, "cityPlaceholder")}
              value={cityName}
              onChange={(e) => setCityName(e.target.value)}
            />
            <select className="field" style={{ maxWidth: 160 }} value={cityTier} onChange={(e) => setCityTier(e.target.value as "1" | "2")}>
              <option value="1">{uiText(lang, "tier1")}</option>
              <option value="2">{uiText(lang, "tier2")}</option>
            </select>
            <button
              className="btn btn-secondary"
              disabled={!cityName}
              onClick={() => submitAnswer(question.key, `${cityName}|${cityTier}`, `${cityName} (tier ${cityTier})`)}
            >
              {uiText(lang, "continueLabel")}
            </button>
          </div>
          <div className="row">
            {question.options.map((o) => (
              <button key={o.value} className="chip" onClick={() => submitAnswer(question.key, o.value, o.label)}>
                {o.label}
              </button>
            ))}
          </div>
          <div className="row">
            <input
              className="field"
              style={{ maxWidth: 260 }}
              placeholder={uiText(lang, "orDescribe")}
              value={freeText}
              onChange={(e) => setFreeText(e.target.value)}
            />
            <button className="btn btn-secondary" disabled={!freeText} onClick={() => submitFreeText(freeText)}>
              {uiText(lang, "useThisAnswer")}
            </button>
          </div>
        </div>
      );
    }
    if (question.type === "multi") {
      const toggle = (v: string) =>
        setMultiSelected((s) => (s.includes(v) ? s.filter((x) => x !== v) : [...s, v]));
      return (
        <div className="stack">
          <div className="row">
            {question.options.map((o) => (
              <button
                key={o.value}
                className={`chip ${multiSelected.includes(o.value) ? "selected" : ""}`}
                onClick={() => toggle(o.value)}
              >
                {o.label}
              </button>
            ))}
          </div>
          <button
            className="btn btn-primary"
            style={{ alignSelf: "flex-start" }}
            onClick={() =>
              submitAnswer(
                question.key,
                multiSelected,
                multiSelected.length
                  ? question.options.filter((o) => multiSelected.includes(o.value)).map((o) => o.label).join(", ")
                  : uiText(lang, "noneForNow"),
              )
            }
          >
            {uiText(lang, "continueLabel")}
          </button>
        </div>
      );
    }
    if (question.type === "budget") {
      return (
        <div className="stack">
          <div className="row">
            {question.options.map((o) => (
              <button key={o.value} className="chip" onClick={() => submitAnswer(question.key, o.value, o.label)}>
                {o.label}
              </button>
            ))}
          </div>
          <div className="row">
            <input
              className="field"
              style={{ maxWidth: 200 }}
              type="number"
              placeholder={uiText(lang, "budgetPlaceholder")}
              value={freeText}
              onChange={(e) => setFreeText(e.target.value)}
            />
            <button
              className="btn btn-secondary"
              disabled={!freeText}
              onClick={() => submitAnswer(question.key, freeText, `Around Rs ${freeText}/mo`)}
            >
              {uiText(lang, "useThisBudget")}
            </button>
          </div>
        </div>
      );
    }
    return null;
  };

  const voiceSupported = !!getSpeechRecognition();

  return (
    <div className="page">
      <ProgressBar step={0} />
      <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start", flexWrap: "wrap", gap: 12 }}>
        <div>
          <h1 style={{ fontSize: 22, marginBottom: 4 }}>{uiText(lang, "heading")}</h1>
          <p className="muted" style={{ marginTop: 0 }}>{uiText(lang, "subheading")}</p>
        </div>
        {advisorMode && (
          <span className="sim-label" style={{ whiteSpace: "nowrap" }}>
            {advisorMode === "online (local AI)" ? "Online advisor (local AI)" : "Offline advisor (rule-based)"}
          </span>
        )}
      </div>

      <div className="row" style={{ marginBottom: 12, gap: 16 }}>
        <label className="row" style={{ gap: 6, fontSize: 13 }}>
          <span className="muted">Language</span>
          <select
            className="field"
            style={{ width: "auto", padding: "6px 10px" }}
            value={lang}
            onChange={(e) => {
              const newLang = e.target.value;
              setLang(newLang);
              setJourneyLang(newLang);
              setTranslationUnavailable(false);
              retranslate(newLang);
            }}
          >
            {LANGS.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
          </select>
        </label>
        <label className="row" style={{ gap: 6, fontSize: 13, cursor: "pointer" }}>
          <input type="checkbox" checked={speakReplies} onChange={(e) => setSpeakReplies(e.target.checked)} />
          <span className="muted">Read replies aloud</span>
        </label>
        <label className="row" style={{ gap: 6, fontSize: 13, cursor: "pointer" }}>
          <input type="checkbox" checked={whatsappView} onChange={(e) => setWhatsappView(e.target.checked)} />
          <span className="muted">Simulated WhatsApp view</span>
        </label>
        {translationUnavailable && (
          <span className="sim-label">Translation needs the local AI &mdash; showing English</span>
        )}
      </div>

      <div
        className="card stack"
        style={{
          minHeight: 320,
          background: whatsappView ? "#e5ddd5" : "var(--card)",
          backgroundImage: whatsappView ? "none" : undefined,
        }}
      >
        <AnimatePresence initial={false}>
          {bubbles.map((b, i) => (
            <motion.div
              key={i}
              initial={{ opacity: 0, x: b.from === "bot" ? -16 : 16 }}
              animate={{ opacity: 1, x: 0 }}
              transition={{ duration: 0.3 }}
              style={{
                alignSelf: b.from === "bot" ? "flex-start" : "flex-end",
                background: whatsappView
                  ? (b.from === "bot" ? "#fff" : "#dcf8c6")
                  : (b.from === "bot" ? "var(--off-white)" : "var(--near-black)"),
                color: whatsappView ? "#111" : (b.from === "bot" ? "var(--near-black)" : "#fff"),
                borderRadius: whatsappView ? 8 : 14,
                padding: "10px 16px",
                maxWidth: "80%",
                boxShadow: whatsappView ? "0 1px 1px rgba(0,0,0,0.15)" : undefined,
              }}
            >
              {b.text}
              {whatsappView && b.from === "user" && (
                <span style={{ fontSize: 11, color: "#4fc3f7", marginLeft: 6 }}>&#10003;&#10003;</span>
              )}
            </motion.div>
          ))}
        </AnimatePresence>
        {typing && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            style={{ alignSelf: "flex-start", color: "var(--muted)", fontSize: 14 }}
          >
            typing&hellip;
          </motion.div>
        )}
        <div ref={bottomRef} />
      </div>

      {error && <div className="error-box" style={{ marginTop: 16 }}>{error} <button className="btn-ghost" onClick={() => fetchNext(answers)}>Retry</button></div>}

      {!typing && !error && (
        <div style={{ marginTop: 20 }}>
          <div className="row" style={{ marginBottom: 12 }}>
            <button
              className={`btn ${recording ? "btn-primary" : "btn-secondary"}`}
              disabled={!voiceSupported}
              onClick={recording ? stopVoice : startVoice}
              title={voiceSupported ? uiText(lang, "speak") : uiText(lang, "voiceUnsupported")}
            >
              {recording ? uiText(lang, "listening") : uiText(lang, "speak")}
            </button>
          </div>
          {renderInput()}
        </div>
      )}

      {done && (
        <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} style={{ marginTop: 24 }}>
          <button className="btn btn-primary" onClick={() => nav("/quote")}>{uiText(lang, "seeMyQuote")}</button>
        </motion.div>
      )}
    </div>
  );
}
