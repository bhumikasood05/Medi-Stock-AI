import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";

import {
  fetchDecisionActions,
  fetchFacilities,
  fetchMedicines,
  fetchProcurementRecommendations,
  fetchRedistributionRecommendations,
  submitDecisionAction,
} from "../api/client";
import StateBanner from "../components/common/StateBanner";
import AuditLogTabPanel from "../components/decisions/AuditLogTabPanel";
import DecisionDetailPanel from "../components/decisions/DecisionDetailPanel";
import ProcurementTabPanel from "../components/decisions/ProcurementTabPanel";
import RedistributionTabPanel from "../components/decisions/RedistributionTabPanel";
import {
  getSliceCountBadge,
  isAbortError,
  normalizeActionsResponse,
  normalizeProcurementResponse,
  normalizeRedistributionResponse,
} from "../utils/decisionHelpers";

const INITIAL_SLICE = { data: null, loading: true, error: "" };

async function loadSliceState(setter, fetcher, normalizer, fallbackError, signal) {
  setter((prev) => ({ ...prev, loading: true, error: "" }));
  try {
    const payload = await fetcher(signal);
    if (signal?.aborted) return;
    setter({ data: normalizer(payload), loading: false, error: "" });
  } catch (err) {
    if (isAbortError(err) || signal?.aborted) return;
    setter((prev) => ({
      data: prev.data,
      loading: false,
      error: err.message || fallbackError,
    }));
  }
}

export default function DecisionsPage({ initialTab = "redistribution" }) {
  const [activeTab, setActiveTab] = useState(initialTab);
  const [facilities, setFacilities] = useState([]);
  const [medicines, setMedicines] = useState([]);
  const [filterError, setFilterError] = useState("");

  const [redistState, setRedistState] = useState(INITIAL_SLICE);
  const [procState, setProcState] = useState(INITIAL_SLICE);
  const [actionsState, setActionsState] = useState(INITIAL_SLICE);

  const [medicineFilter, setMedicineFilter] = useState("");
  const [facilityFilter, setFacilityFilter] = useState("");
  const [urgencyFilter, setUrgencyFilter] = useState("");
  const [selectedDetail, setSelectedDetail] = useState(null);

  const [submittingId, setSubmittingId] = useState("");
  const [actionError, setActionError] = useState("");
  const [actionNotice, setActionNotice] = useState("");

  useEffect(() => {
    setActiveTab(initialTab);
  }, [initialTab]);

  useEffect(() => {
    const controller = new AbortController();
    Promise.allSettled([
      fetchFacilities({ limit: 50, signal: controller.signal }),
      fetchMedicines({ limit: 50, signal: controller.signal }),
    ])
      .then(([facOutcome, medOutcome]) => {
        if (controller.signal.aborted) return;
        if (facOutcome.status === "fulfilled") setFacilities(facOutcome.value.items || []);
        if (medOutcome.status === "fulfilled") setMedicines(medOutcome.value.items || []);
        if (facOutcome.status === "rejected" && !isAbortError(facOutcome.reason)) {
          setFilterError(facOutcome.reason?.message || "Failed to load facilities.");
        } else if (medOutcome.status === "rejected" && !isAbortError(medOutcome.reason)) {
          setFilterError(medOutcome.reason?.message || "Failed to load medicines.");
        } else {
          setFilterError("");
        }
      })
      .catch((err) => {
        if (!isAbortError(err) && !controller.signal.aborted) {
          setFilterError(err?.message || "Failed to load Decision Center filters.");
        }
      });
    return () => controller.abort();
  }, []);

  const loadRedistribution = useCallback(
    (signal) =>
      loadSliceState(
        setRedistState,
        (sig) =>
          fetchRedistributionRecommendations({
            limit: 100,
            medicineId: medicineFilter,
            urgency: urgencyFilter,
            signal: sig,
          }),
        normalizeRedistributionResponse,
        "Failed to load redistribution recommendations.",
        signal
      ),
    [medicineFilter, urgencyFilter]
  );

  const loadProcurement = useCallback(
    (signal) =>
      loadSliceState(
        setProcState,
        (sig) =>
          fetchProcurementRecommendations({
            limit: 100,
            facilityId: facilityFilter,
            medicineId: medicineFilter,
            urgency: urgencyFilter,
            signal: sig,
          }),
        normalizeProcurementResponse,
        "Failed to load procurement recommendations.",
        signal
      ),
    [facilityFilter, medicineFilter, urgencyFilter]
  );

  const loadActions = useCallback(
    (signal) =>
      loadSliceState(
        setActionsState,
        (sig) => fetchDecisionActions({ limit: 100, signal: sig }),
        normalizeActionsResponse,
        "Failed to load logged decision audit trail.",
        signal
      ),
    []
  );

  useEffect(() => {
    const controller = new AbortController();
    loadRedistribution(controller.signal);
    return () => controller.abort();
  }, [loadRedistribution]);

  useEffect(() => {
    const controller = new AbortController();
    loadProcurement(controller.signal);
    return () => controller.abort();
  }, [loadProcurement]);

  useEffect(() => {
    const controller = new AbortController();
    loadActions(controller.signal);
    return () => controller.abort();
  }, [loadActions]);

  const handleRefreshAll = () => {
    setActionError("");
    Promise.allSettled([
      loadRedistribution(),
      loadProcurement(),
      loadActions(),
    ]).catch((err) => {
      if (!isAbortError(err)) {
        setActionError(err?.message || "Failed to refresh Decision Center data.");
      }
    });
  };

  const handleDecision = async (type, item, decision) => {
    setSubmittingId(item.recommendation_id);
    setActionError("");
    setActionNotice("");

    const payload =
      type === "REDISTRIBUTION"
        ? {
            action_type: "REDISTRIBUTION",
            decision,
            source_facility_id: item.source_facility_id,
            target_facility_id: item.destination_facility_id,
            medicine_id: item.medicine_id,
            quantity: item.recommended_quantity,
            batch_id: item.batch_id,
            rationale: item.reason,
          }
        : {
            action_type: "PROCUREMENT",
            decision,
            target_facility_id: item.facility_id,
            medicine_id: item.medicine_id,
            quantity: item.recommended_order_quantity,
            rationale: item.reason,
          };

    try {
      const logged = await submitDecisionAction(payload);
      setActionNotice(
        `Decision #${logged.id} (${logged.action_type} — ${logged.status}) recorded in action_logs. Inventory quantities were not automatically modified.`
      );
      await Promise.allSettled([
        loadRedistribution(),
        loadProcurement(),
        loadActions(),
      ]);
    } catch (err) {
      setActionError(err.message || "Failed to record decision.");
    } finally {
      setSubmittingId("");
    }
  };

  const redistItems = redistState.data?.items || [];
  const procItems = procState.data?.items || [];
  const actionItems = actionsState.data?.items || [];
  const anyLoading = redistState.loading || procState.loading || actionsState.loading;

  const switchTab = (tab) => {
    setActiveTab(tab);
    setSelectedDetail(null);
  };

  return (
    <>
      <StateBanner
        variant="warning"
        title="Decision Support Only (Simulated Data)"
        message="Recommendations below are generated from simulated inventory and ML demand forecasts. Approving or rejecting logs your decision in action_logs for review only—it does not modify inventory or execute physical transfers/orders."
      />

      {filterError && (
        <StateBanner variant="warning" title="Filter Metadata" message={filterError} />
      )}
      {actionError && (
        <StateBanner variant="danger" title="Action Error" message={actionError} />
      )}
      {actionNotice && (
        <StateBanner variant="info" title="Decision Logged" message={actionNotice} />
      )}

      <div className="card-grid">
        <div className="card">
          <div className="card-header">
            <span className="card-title">FEFO Redistribution Plans</span>
            <span className="badge badge--neutral">Recommended</span>
          </div>
          <div className="kpi-value">
            {redistState.loading && !redistState.data
              ? "Loading..."
              : redistState.error && !redistState.data
                ? "Error"
                : redistState.data?.total ?? 0}
          </div>
          <p className="card-muted">
            {redistState.loading && !redistState.data
              ? "Computing cold-chain & FEFO transfer matches..."
              : `${redistState.data?.totalRecommendedUnits ?? 0} total units across cold-chain & shelf-life safe pairs.`}
          </p>
        </div>

        <div className="card">
          <div className="card-header">
            <span className="card-title">Procurement Priorities</span>
            <span className="badge badge--warning">Below Reorder Point</span>
          </div>
          <div className="kpi-value">
            {procState.loading && !procState.data
              ? "Loading..."
              : procState.error && !procState.data
                ? "Error"
                : procState.data?.total ?? 0}
          </div>
          <p className="card-muted">
            {procState.loading && !procState.data
              ? "Computing lead-time & safety-stock needs..."
              : `${procState.data?.totalRecommendedUnits ?? 0} units (~$${(
                  procState.data?.totalEstimatedCostUsd ?? 0
                ).toFixed(2)} simulated).`}
          </p>
        </div>

        <div className="card">
          <div className="card-header">
            <span className="card-title">Logged Human Decisions</span>
            <span className="badge badge--success">Audit Log</span>
          </div>
          <div className="kpi-value">
            {actionsState.loading && !actionsState.data
              ? "Loading..."
              : actionsState.error && !actionsState.data
                ? "Error"
                : `${actionsState.data?.approvedCount ?? 0} Approved / ${actionsState.data?.rejectedCount ?? 0} Rejected`}
          </div>
          <p className="card-muted">Persisted in PostgreSQL action_logs table.</p>
        </div>
      </div>

      <div className="card">
        <div className="card-header toolbar">
          <div className="tab-bar" role="tablist" aria-label="Decision Center views">
            <button
              type="button"
              role="tab"
              id="tab-redistribution"
              aria-controls="panel-redistribution"
              aria-selected={activeTab === "redistribution"}
              className={`tab-btn ${activeTab === "redistribution" ? "active" : ""}`}
              onClick={() => switchTab("redistribution")}
            >
              Redistribution ({getSliceCountBadge(redistState, redistState.data?.total ?? 0)})
            </button>
            <button
              type="button"
              role="tab"
              id="tab-procurement"
              aria-controls="panel-procurement"
              aria-selected={activeTab === "procurement"}
              className={`tab-btn ${activeTab === "procurement" ? "active" : ""}`}
              onClick={() => switchTab("procurement")}
            >
              Procurement ({getSliceCountBadge(procState, procState.data?.total ?? 0)})
            </button>
            <button
              type="button"
              role="tab"
              id="tab-audit"
              aria-controls="panel-audit"
              aria-selected={activeTab === "audit"}
              className={`tab-btn ${activeTab === "audit" ? "active" : ""}`}
              onClick={() => switchTab("audit")}
            >
              Decision Audit Log ({getSliceCountBadge(actionsState, actionsState.data?.total ?? 0)})
            </button>
          </div>

          <div className="toolbar">
            {activeTab === "procurement" && (
              <select
                className="select-input"
                value={facilityFilter}
                onChange={(e) => setFacilityFilter(e.target.value)}
                aria-label="Filter by facility"
              >
                <option value="">All Facilities</option>
                {facilities.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.code} — {f.name}
                  </option>
                ))}
              </select>
            )}

            {activeTab !== "audit" && (
              <>
                <select
                  className="select-input"
                  value={medicineFilter}
                  onChange={(e) => setMedicineFilter(e.target.value)}
                  aria-label="Filter by medicine"
                >
                  <option value="">All Medicines</option>
                  {medicines.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name}
                    </option>
                  ))}
                </select>

                <select
                  className="select-input"
                  value={urgencyFilter}
                  onChange={(e) => setUrgencyFilter(e.target.value)}
                  aria-label="Filter by urgency"
                >
                  <option value="">All Urgencies</option>
                  <option value="Critical">Critical</option>
                  <option value="High">High</option>
                  <option value="Medium">Medium</option>
                </select>
              </>
            )}

            <button
              className="btn"
              type="button"
              onClick={handleRefreshAll}
              disabled={anyLoading}
            >
              <RefreshCw size={14} aria-hidden="true" />
              <span>{anyLoading ? "Refreshing..." : "Refresh"}</span>
            </button>
          </div>
        </div>
      </div>

      <DecisionDetailPanel detail={selectedDetail} />

      {activeTab === "redistribution" && (
        <RedistributionTabPanel
          state={redistState}
          items={redistItems}
          selectedDetailId={selectedDetail?.id}
          submittingId={submittingId}
          onSelectDetail={setSelectedDetail}
          onDecision={handleDecision}
        />
      )}

      {activeTab === "procurement" && (
        <ProcurementTabPanel
          state={procState}
          items={procItems}
          selectedDetailId={selectedDetail?.id}
          submittingId={submittingId}
          onSelectDetail={setSelectedDetail}
          onDecision={handleDecision}
        />
      )}

      {activeTab === "audit" && (
        <AuditLogTabPanel state={actionsState} items={actionItems} />
      )}
    </>
  );
}
