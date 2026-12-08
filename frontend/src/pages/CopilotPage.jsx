import { useEffect, useState } from "react";
import { Brain, Send, ShieldAlert, Trash2 } from "lucide-react";

import {
  askCopilot,
  fetchCopilotStatus,
  fetchFacilities,
  fetchMedicines,
} from "../api/client";
import StateBanner from "../components/common/StateBanner";
import { isAbortError } from "../utils/decisionHelpers";

const DEFAULT_SUGGESTIONS = [
  "Which facilities have the highest stockout risk?",
  "Which medicines need urgent procurement?",
  "Which batches are approaching expiry?",
  "Why is redistribution recommended?",
  "Which facilities could benefit from surplus stock?",
  "What are the top five urgent actions?",
];

const URGENCY_BADGE = {
  Critical: "badge badge--danger",
  CRITICAL_EXPIRY: "badge badge--danger",
  EXPIRED: "badge badge--danger",
  High: "badge badge--warning",
  NEAR_EXPIRY: "badge badge--warning",
  Medium: "badge badge--neutral",
  Low: "badge badge--success",
};

export default function CopilotPage() {
  const [status, setStatus] = useState(null);
  const [facilities, setFacilities] = useState([]);
  const [medicines, setMedicines] = useState([]);

  const [facilityFilter, setFacilityFilter] = useState("");
  const [medicineFilter, setMedicineFilter] = useState("");
  const [questionInput, setQuestionInput] = useState("");
  const [messages, setMessages] = useState([]);

  const [asking, setAsking] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    Promise.allSettled([
      fetchCopilotStatus({ signal: controller.signal }),
      fetchFacilities({ limit: 50, signal: controller.signal }),
      fetchMedicines({ limit: 50, signal: controller.signal }),
    ])
      .then(([statusRes, facRes, medRes]) => {
        if (controller.signal.aborted) return;
        const errors = [];
        if (statusRes.status === "fulfilled") {
          setStatus(statusRes.value);
        } else if (!isAbortError(statusRes.reason)) {
          errors.push(statusRes.reason?.message || "Unable to load AI Copilot status.");
        }
        if (facRes.status === "fulfilled") {
          setFacilities(facRes.value.items || []);
        } else if (!isAbortError(facRes.reason)) {
          errors.push(facRes.reason?.message || "Unable to load facilities.");
        }
        if (medRes.status === "fulfilled") {
          setMedicines(medRes.value.items || []);
        } else if (!isAbortError(medRes.reason)) {
          errors.push(medRes.reason?.message || "Unable to load medicines.");
        }
        if (errors.length > 0) {
          setError(errors[0]);
        }
      })
      .catch((err) => {
        if (!isAbortError(err) && !controller.signal.aborted) {
          setError(err?.message || "Unable to load AI Decision Copilot metadata.");
        }
      });

    return () => controller.abort();
  }, []);

  const handleAsk = async (promptText) => {
    const trimmed = (promptText ?? questionInput).trim();
    if (trimmed.length < 3) {
      setError("Please enter a question of at least 3 characters.");
      return;
    }

    setError("");
    setAsking(true);

    const historyPayload = messages
      .slice(-6)
      .map((msg) => ({ role: msg.role, content: msg.text }));

    setMessages((prev) => [
      ...prev,
      { id: `u-${Date.now()}`, role: "user", text: trimmed },
    ]);
    if (!promptText) {
      setQuestionInput("");
    }

    try {
      const response = await askCopilot({
        question: trimmed,
        history: historyPayload,
        facilityId: facilityFilter,
        medicineId: medicineFilter,
      });

      setMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: "assistant",
          text: response.answer,
          payload: response,
        },
      ]);
    } catch (err) {
      if (!isAbortError(err)) {
        setError(err.message || "Unable to reach AI Decision Copilot.");
      }
    } finally {
      setAsking(false);
    }
  };

  const triggerAsk = (promptText) => {
    handleAsk(promptText).catch((err) => {
      if (!isAbortError(err)) {
        setError(err?.message || "Unable to reach AI Decision Copilot.");
      }
    });
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    triggerAsk();
  };

  const suggestions = status?.suggested_questions || DEFAULT_SUGGESTIONS;

  return (
    <>
      <StateBanner
        variant="warning"
        title="Grounded Decision Support Only (Simulated Data)"
        message="This Copilot answers exclusively from live MediStock Stage 1–4 APIs using simulated inventory data. It does not diagnose patients, prescribe medicines, or automatically modify inventory or approvals."
      />

      <div className="card">
        <div className="card-header toolbar">
          <div>
            <h2 className="card-title" style={{ display: "flex", alignItems: "center", gap: "8px" }}>
              <Brain size={18} aria-hidden="true" />
              <span>AI Decision Copilot</span>
            </h2>
            <p className="card-muted" style={{ marginTop: "4px" }}>
              Provider Mode:{" "}
              <strong>
                {status?.gemini_configured
                  ? `Gemini REST (${status.model_name})`
                  : "Grounded Local Synthesis Engine (Gemini Key Not Set)"}
              </strong>
            </p>
          </div>

          <div className="toolbar">
            <select
              className="select-input"
              value={facilityFilter}
              onChange={(e) => setFacilityFilter(e.target.value)}
              aria-label="Scope question to facility"
            >
              <option value="">All Facilities</option>
              {facilities.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.code} — {f.name}
                </option>
              ))}
            </select>

            <select
              className="select-input"
              value={medicineFilter}
              onChange={(e) => setMedicineFilter(e.target.value)}
              aria-label="Scope question to medicine"
            >
              <option value="">All Medicines</option>
              {medicines.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.name}
                </option>
              ))}
            </select>

            {messages.length > 0 && (
              <button
                type="button"
                className="btn"
                onClick={() => {
                  setMessages([]);
                  setError("");
                }}
              >
                <Trash2 size={14} aria-hidden="true" />
                <span>Clear Session</span>
              </button>
            )}
          </div>
        </div>

        <div style={{ marginBottom: "12px" }}>
          <p className="card-muted" style={{ marginBottom: "8px" }}>
            Suggested Supply-Chain Questions:
          </p>
          <div className="chip-row">
            {suggestions.map((q) => (
              <button
                key={q}
                type="button"
                className="prompt-chip"
                disabled={asking}
                onClick={() => triggerAsk(q)}
              >
                {q}
              </button>
            ))}
          </div>
        </div>

        <form className="chat-form" onSubmit={handleSubmit}>
          <input
            type="text"
            className="text-input"
            placeholder="Ask about stockout risks, urgent procurement, expiring batches, or redistribution..."
            value={questionInput}
            onChange={(e) => setQuestionInput(e.target.value)}
            disabled={asking}
            maxLength={600}
            aria-label="Ask AI Decision Copilot"
          />
          <button
            type="submit"
            className="btn btn--primary"
            disabled={asking || questionInput.trim().length < 3}
          >
            <Send size={14} aria-hidden="true" />
            <span>{asking ? "Analyzing..." : "Ask Copilot"}</span>
          </button>
        </form>
      </div>

      {error && <StateBanner variant="danger" title="Copilot Error" message={error} />}

      {messages.length === 0 ? (
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">Session Ready</h2>
            <span className="badge badge--neutral">Read-Only</span>
          </div>
          <p className="card-muted">
            Select any suggested question above or ask your own question. Every answer cites
            exact simulated facility names, medicines, quantities, calculations, and supporting APIs.
          </p>
        </div>
      ) : (
        <div className="chat-feed" aria-live="polite" aria-label="Copilot conversation">
          {messages.map((msg) => {
            if (msg.role === "user") {
              return (
                <div key={msg.id} className="chat-msg chat-msg--user">
                  <strong>You:</strong> {msg.text}
                </div>
              );
            }

            const res = msg.payload;
            return (
              <div key={msg.id} className="chat-msg chat-msg--assistant">
                <div className="card-header" style={{ flexWrap: "wrap" }}>
                  <span className="card-title">MediStock AI Copilot</span>
                  <div className="action-btn-group">
                    <span
                      className={
                        res.provider_used === "gemini_api"
                          ? "badge badge--success"
                          : "badge badge--neutral"
                      }
                    >
                      {res.provider_label}
                    </span>
                    {res.fallback_used && (
                      <span className="badge badge--warning">
                        Local Fallback ({res.fallback_reason})
                      </span>
                    )}
                    {res.refused_for_safety && (
                      <span className="badge badge--danger">Safety Guardrail</span>
                    )}
                    <span className="badge badge--warning">Simulated Data</span>
                  </div>
                </div>

                <p style={{ margin: "4px 0 8px", lineHeight: 1.55 }}>{res.answer}</p>

                {res.summary_points?.length > 0 && (
                  <ul className="explanation-list">
                    {res.summary_points.map((pt, idx) => (
                      <li key={idx}>{pt}</li>
                    ))}
                  </ul>
                )}

                {res.evidence_items?.length > 0 && (
                  <div className="evidence-grid">
                    {res.evidence_items.map((ev, idx) => (
                      <div key={idx} className="evidence-card">
                        <div className="card-header" style={{ marginBottom: 0 }}>
                          <strong style={{ fontSize: "0.88rem" }}>
                            {ev.facility_name}
                          </strong>
                          <span
                            className={
                              URGENCY_BADGE[ev.risk_or_urgency] || "badge badge--neutral"
                            }
                          >
                            {ev.risk_or_urgency}
                          </span>
                        </div>
                        <div style={{ fontSize: "0.86rem", fontWeight: 600 }}>
                          {ev.medicine_name}
                        </div>
                        <div className="mono" style={{ fontSize: "0.79rem" }}>
                          {ev.quantity_and_forecast}
                        </div>
                        <div className="card-muted" style={{ fontSize: "0.82rem" }}>
                          {ev.calculation_or_reasoning}
                        </div>
                        <div className="mono" style={{ fontSize: "0.75rem", color: "#0b6e8c" }}>
                          Source: {ev.supporting_api} (Simulated)
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                <div
                  className="card-muted"
                  style={{
                    marginTop: "12px",
                    paddingTop: "10px",
                    borderTop: "1px solid var(--color-border)",
                    display: "flex",
                    alignItems: "center",
                    gap: "6px",
                    fontSize: "0.8rem",
                  }}
                >
                  <ShieldAlert size={14} aria-hidden="true" style={{ flexShrink: 0 }} />
                  <span>{res.verification_prompt}</span>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </>
  );
}
