import StateBanner from "../common/StateBanner";
import { DECISION_BADGE } from "./decisionStyles";

export default function AuditLogTabPanel({ state, items }) {
  return (
    <div
      className="card"
      role="tabpanel"
      id="panel-audit"
      aria-labelledby="tab-audit"
    >
      <div className="card-header">
        <h2 className="card-title">Logged Decisions Audit Trail (action_logs)</h2>
        <span className="badge badge--warning">
          Simulated — No Stock Auto-Modified
        </span>
      </div>

      {state.error && (
        <StateBanner
          variant="danger"
          title="Audit Log Load Error"
          message={state.error}
        />
      )}

      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th scope="col">ID</th>
              <th scope="col">Type</th>
              <th scope="col">Source -&gt; Target</th>
              <th scope="col">Medicine</th>
              <th scope="col">Quantity</th>
              <th scope="col">Status</th>
              <th scope="col">Rationale</th>
            </tr>
          </thead>
          <tbody>
            {state.loading && items.length === 0 ? (
              <tr>
                <td colSpan={7} className="card-muted">
                  Loading logged decisions...
                </td>
              </tr>
            ) : state.error && items.length === 0 ? (
              <tr>
                <td colSpan={7} className="card-muted">
                  Unable to load decision audit log. Click Refresh to retry.
                </td>
              </tr>
            ) : items.length === 0 ? (
              <tr>
                <td colSpan={7} className="card-muted">
                  No decisions logged yet. Approve or reject a recommendation to record an audit entry.
                </td>
              </tr>
            ) : (
              items.map((act) => (
                <tr key={act.id}>
                  <td className="mono">#{act.id}</td>
                  <td className="mono">{act.action_type}</td>
                  <td>
                    {act.source_facility_code
                      ? `${act.source_facility_code} → ${act.target_facility_code}`
                      : act.target_facility_code}
                  </td>
                  <td>{act.medicine_name}</td>
                  <td className="mono">
                    {act.quantity} {act.medicine_unit}
                  </td>
                  <td>
                    <span className={DECISION_BADGE[act.status]}>
                      {act.status}
                    </span>
                  </td>
                  <td style={{ whiteSpace: "normal", minWidth: "260px" }}>
                    {act.rationale}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
