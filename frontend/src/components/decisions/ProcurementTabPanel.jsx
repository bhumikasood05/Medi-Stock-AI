import StateBanner from "../common/StateBanner";
import DecisionActionButtons from "./DecisionActionButtons";
import { DECISION_BADGE, URGENCY_BADGE } from "./decisionStyles";

export default function ProcurementTabPanel({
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
      id="panel-procurement"
      aria-labelledby="tab-procurement"
    >
      <div className="card-header">
        <h2 className="card-title">Intelligent Procurement Priorities</h2>
        <span className="card-muted">
          Click any row to inspect safety stock &amp; order math
        </span>
      </div>

      {state.error && (
        <StateBanner
          variant="danger"
          title="Procurement Load Error"
          message={state.error}
        />
      )}

      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th scope="col">Facility</th>
              <th scope="col">Medicine</th>
              <th scope="col">Usable / Reorder Pt</th>
              <th scope="col">Supplier (Lead Time)</th>
              <th scope="col">Order Qty</th>
              <th scope="col">Est. Cost</th>
              <th scope="col">Order By</th>
              <th scope="col">Urgency</th>
              <th scope="col">Status</th>
              <th scope="col">Review Action</th>
            </tr>
          </thead>
          <tbody>
            {state.loading && items.length === 0 ? (
              <tr>
                <td colSpan={10} className="card-muted">
                  Calculating procurement needs...
                </td>
              </tr>
            ) : state.error && items.length === 0 ? (
              <tr>
                <td colSpan={10} className="card-muted">
                  Unable to load procurement recommendations. Click Refresh to retry.
                </td>
              </tr>
            ) : items.length === 0 ? (
              <tr>
                <td colSpan={10} className="card-muted">
                  No procurement recommendations needed for current filters.
                </td>
              </tr>
            ) : (
              items.map((item) => {
                const selectProc = () =>
                  onSelectDetail({
                    id: item.recommendation_id,
                    title: `Procurement Plan: ${item.facility_code} — ${item.medicine_name}`,
                    reason: item.reason,
                    breakdown: item.calculation_breakdown,
                    status: item.decision_status,
                    actionId: item.logged_action_id,
                  });
                return (
                  <tr
                    key={item.recommendation_id}
                    tabIndex={0}
                    aria-label={`Inspect procurement for ${item.facility_code} ${item.medicine_name}`}
                    className={`clickable-row ${
                      selectedDetailId === item.recommendation_id ? "is-selected" : ""
                    }`}
                    onClick={selectProc}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        selectProc();
                      }
                    }}
                  >
                    <td>
                      <strong>{item.facility_code}</strong>
                    </td>
                    <td>{item.medicine_name}</td>
                    <td className="mono">
                      {item.usable_stock} / {item.reorder_point_units}
                    </td>
                    <td>
                      {item.supplier_name.replace(" (Simulated)", "")} (
                      {item.lead_time_days}d)
                    </td>
                    <td className="mono">
                      <strong>
                        {item.recommended_order_quantity} {item.medicine_unit}
                      </strong>
                    </td>
                    <td className="mono">
                      ${(Number(item.estimated_cost_usd) || 0).toFixed(2)}
                    </td>
                    <td className="mono">{item.order_by_date || "N/A"}</td>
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
                        actionType="PROCUREMENT"
                        item={item}
                        approveLabel={`Approve procurement order for ${item.facility_code} ${item.medicine_name}`}
                        rejectLabel={`Reject procurement order for ${item.facility_code} ${item.medicine_name}`}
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
