import { Check, X } from "lucide-react";

export default function DecisionActionButtons({
  actionType,
  item,
  approveLabel,
  rejectLabel,
  submittingId,
  onDecision,
}) {
  const isSubmitting = submittingId === item.recommendation_id;
  return (
    <div className="action-btn-group">
      <button
        type="button"
        className="btn btn--approve"
        aria-label={approveLabel}
        disabled={isSubmitting || item.decision_status === "APPROVED"}
        onClick={() => onDecision(actionType, item, "APPROVED")}
      >
        <Check size={13} aria-hidden="true" />
        <span>Approve</span>
      </button>
      <button
        type="button"
        className="btn btn--reject"
        aria-label={rejectLabel}
        disabled={isSubmitting || item.decision_status === "REJECTED"}
        onClick={() => onDecision(actionType, item, "REJECTED")}
      >
        <X size={13} aria-hidden="true" />
        <span>Reject</span>
      </button>
    </div>
  );
}
