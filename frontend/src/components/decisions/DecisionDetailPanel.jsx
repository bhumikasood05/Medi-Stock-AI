import { DECISION_BADGE } from "./decisionStyles";

export default function DecisionDetailPanel({ detail }) {
  if (!detail) return null;
  return (
    <div className="card explanation-box">
      <div className="card-header">
        <h2 className="card-title">{detail.title}</h2>
        <span className={DECISION_BADGE[detail.status]}>
          {detail.status}
          {detail.actionId ? ` (#${detail.actionId})` : ""}
        </span>
      </div>
      <p
        className="card-muted"
        style={{ color: "var(--color-text-primary)", fontWeight: 500 }}
      >
        {detail.reason}
      </p>
      <ul className="explanation-list">
        {detail.breakdown.map((line, idx) => (
          <li key={idx}>{line}</li>
        ))}
      </ul>
    </div>
  );
}
