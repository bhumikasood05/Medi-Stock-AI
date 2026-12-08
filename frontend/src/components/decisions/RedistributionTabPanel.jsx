import StateBanner from "../common/StateBanner";
import DecisionActionButtons from "./DecisionActionButtons";
import { DECISION_BADGE, URGENCY_BADGE } from "./decisionStyles";

export default function RedistributionTabPanel({
  state,
  items,
  selectedDetailId,
  submittingId,
  onSelectDetail,
  onDecision,
}) {
  return (
    <div
      className="card"
      role="tabpanel"
      id="panel-redistribution"
      aria-labelledby="tab-redistribution"
    >
      <div className="card-header">
        <h2 className="card-title">FEFO-Aware Redistribution Recommendations</h2>
        <span className="card-muted">
          Click any row to inspect calculation breakdown
        </span>
      </div>

      {state.error && (
        <StateBanner
          variant="danger"
          title="Redistribution Load Error"
          message={state.error}
        />
      )}

      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th scope="col">Source -&gt; Destination</th>
              <th scope="col">Medicine</th>
              <th scope="col">FEFO Batch (Expiry)</th>
              <th scope="col">Qty</th>
              <th scope="col">Runway Impact</th>
              <th scope="col">Distance / Transit</th>
              <th scope="col">Urgency</th>
              <th scope="col">Decision Status</th>
              <th scope="col">Review Action</th>
            </tr>
          </thead>
          <tbody>
            {state.loading && items.length === 0 ? (
              <tr>
                <td colSpan={9} className="card-muted">
                  Evaluating FEFO transfer options...
                </td>
              </tr>
            ) : state.error && items.length === 0 ? (
              <tr>
                <td colSpan={9} className="card-muted">
                  Unable to load redistribution recommendations. Click Refresh to retry.
                </td>
              </tr>
            ) : items.length === 0 ? (
              <tr>
                <td colSpan={9} className="card-muted">
                  No eligible redistribution transfers match the current filters.
                </td>
              </tr>
            ) : (
              items.map((item) => {
                const selectRedist = () =>
                  onSelectDetail({
                    id: item.recommendation_id,
                    title: `Transfer Plan: ${item.source_facility_code} → ${item.destination_facility_code} (${item.medicine_name})`,
                    reason: item.reason,
                    breakdown: item.calculation_breakdown,
                    status: item.decision_status,
                    actionId: item.logged_action_id,
                  });
                return (
                  <tr
                    key={item.recommendation_id}
                    tabIndex={0}
                    aria-label={`Inspect transfer ${item.source_facility_code} to ${item.destination_facility_code} for ${item.medicine_name}`}
                    className={`clickable-row ${
                      selectedDetailId === item.recommendation_id ? "is-selected" : ""
                    }`}
                    onClick={selectRedist}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        selectRedist();
                      }
                    }}
                  >
                    <td>
                      <strong>{item.source_facility_code}</strong> →{" "}
                      <strong>{item.destination_facility_code}</strong>
                    </td>
                    <td>{item.medicine_name}</td>
                    <td className="mono">
                      {item.batch_number} ({item.days_until_expiry}d)
                    </td>
                    <td className="mono">
                      {item.recommended_quantity} {item.medicine_unit}
                    </td>
                    <td className="mono">
                      {item.recipient_days_remaining_before ?? 0}d →{" "}
                      {item.recipient_days_remaining_after}d
                    </td>
                    <td className="mono">
                      {item.distance_km} km ({item.estimated_transit_days}d)
                    </td>
                    <td>
                      <span className={URGENCY_BADGE[item.urgency]}>
                        {item.urgency}
                      </span>
                    </td>
                    <td>
                      <span className={DECISION_BADGE[item.decision_status]}>
                        {item.decision_status}
                        {item.logged_action_id ? ` #${item.logged_action_id}` : ""}
                      </span>
                    </td>
                    <td onClick={(e) => e.stopPropagation()}>
                      <DecisionActionButtons
                        actionType="REDISTRIBUTION"
                        item={item}
                        approveLabel={`Approve transfer from ${item.source_facility_code} to ${item.destination_facility_code} for ${item.medicine_name}`}
                        rejectLabel={`Reject transfer from ${item.source_facility_code} to ${item.destination_facility_code} for ${item.medicine_name}`}
                        submittingId={submittingId}
                        onDecision={onDecision}
                      />
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
