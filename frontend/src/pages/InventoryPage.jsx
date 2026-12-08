import { useCallback, useEffect, useState } from "react";
import { Database, RefreshCw } from "lucide-react";

import {
  fetchBatches,
  fetchFacilities,
  fetchMedicines,
  fetchSuppliers,
  seedSimulatedDataset,
} from "../api/client";
import StateBanner from "../components/common/StateBanner";
import { isAbortError } from "../utils/decisionHelpers";

export default function InventoryPage() {
  const [facilities, setFacilities] = useState([]);
  const [suppliers, setSuppliers] = useState([]);
  const [medicines, setMedicines] = useState([]);
  const [batches, setBatches] = useState([]);
  const [selectedFacility, setSelectedFacility] = useState("");
  const [loading, setLoading] = useState(true);
  const [seeding, setSeeding] = useState(false);
  const [error, setError] = useState("");
  const [seedInfo, setSeedInfo] = useState("");

  const loadData = useCallback(
    async (signal) => {
      setLoading(true);
      setError("");
      try {
        const [facRes, supRes, medRes, batchRes] = await Promise.all([
          fetchFacilities({ limit: 50, signal }),
          fetchSuppliers({ limit: 50, signal }),
          fetchMedicines({ limit: 50, signal }),
          fetchBatches({ limit: 100, facilityId: selectedFacility, signal }),
        ]);
        if (signal?.aborted) return;
        setFacilities(facRes.items || []);
        setSuppliers(supRes.items || []);
        setMedicines(medRes.items || []);
        setBatches(batchRes.items || []);
      } catch (err) {
        if (isAbortError(err) || signal?.aborted) return;
        setError(err.message || "Failed to load simulated inventory data.");
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [selectedFacility]
  );

  useEffect(() => {
    const controller = new AbortController();
    loadData(controller.signal);
    return () => controller.abort();
  }, [loadData]);

  const handleSeed = async () => {
    setSeeding(true);
    setError("");
    setSeedInfo("");
    try {
      const res = await seedSimulatedDataset();
      setSeedInfo(
        `Seeded simulated records: +${res.facilities_inserted} facilities, +${res.medicines_inserted} medicines, +${res.batches_inserted} batches, +${res.consumption_logs_inserted} consumption logs.`
      );
      await loadData();
    } catch (err) {
      setError(err.message || "Failed to seed simulated dataset.");
    } finally {
      setSeeding(false);
    }
  };

  return (
    <>
      <StateBanner
        variant="warning"
        title="Simulated Inventory Dataset"
        message="All facilities, suppliers, medicines, batches, and consumption logs shown below are simulated for hackathon demonstration (is_simulated = true)."
      />

      {error && <StateBanner variant="danger" title="API Error" message={error} />}
      {seedInfo && <StateBanner variant="info" title="Seeding Complete" message={seedInfo} />}

      <div className="card-grid">
        <div className="card">
          <div className="card-header">
            <span className="card-title">Simulated Facilities</span>
            <span className="badge badge--success">{facilities.length}</span>
          </div>
          <p className="card-muted">District Hospital, PHCs, and Rural Clinics.</p>
        </div>
        <div className="card">
          <div className="card-header">
            <span className="card-title">Essential Medicines</span>
            <span className="badge badge--success">{medicines.length}</span>
          </div>
          <p className="card-muted">Includes cold-chain and critical care items.</p>
        </div>
        <div className="card">
          <div className="card-header">
            <span className="card-title">Active Suppliers</span>
            <span className="badge badge--success">{suppliers.length}</span>
          </div>
          <p className="card-muted">Configured with simulated delivery lead times.</p>
        </div>
        <div className="card">
          <div className="card-header">
            <span className="card-title">Tracked Batches</span>
            <span className="badge badge--success">{batches.length}</span>
          </div>
          <p className="card-muted">Ordered by earliest expiry date (FEFO).</p>
        </div>
      </div>

      <div className="card">
        <div className="card-header toolbar">
          <h2 className="card-title">Batch Inventory Explorer</h2>
          <div className="toolbar">
            <select
              className="select-input"
              value={selectedFacility}
              onChange={(e) => setSelectedFacility(e.target.value)}
              aria-label="Filter batches by facility"
            >
              <option value="">All Facilities</option>
              {facilities.map((fac) => (
                <option key={fac.id} value={fac.id}>
                  {fac.code} — {fac.name}
                </option>
              ))}
            </select>

            <button
              className="btn"
              type="button"
              onClick={() => loadData()}
              disabled={loading}
            >
              <RefreshCw size={14} aria-hidden="true" />
              <span>{loading ? "Loading..." : "Refresh"}</span>
            </button>

            <button
              className="btn btn--primary"
              type="button"
              onClick={handleSeed}
              disabled={seeding}
            >
              <Database size={14} aria-hidden="true" />
              <span>{seeding ? "Seeding..." : "Seed Simulated Data"}</span>
            </button>
          </div>
        </div>

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">Facility</th>
                <th scope="col">Medicine</th>
                <th scope="col">Batch #</th>
                <th scope="col">On Hand</th>
                <th scope="col">Expiry Date</th>
                <th scope="col">Status</th>
                <th scope="col">Data Label</th>
              </tr>
            </thead>
            <tbody>
              {batches.length === 0 ? (
                <tr>
                  <td colSpan={7} className="card-muted">
                    {loading
                      ? "Loading inventory batches..."
                      : "No inventory batches found. Click 'Seed Simulated Data' to populate."}
                  </td>
                </tr>
              ) : (
                batches.map((batch) => (
                  <tr key={batch.id}>
                    <td>
                      <strong>{batch.facility_code}</strong>{" "}
                      <span className="card-muted">{batch.facility_name}</span>
                    </td>
                    <td>{batch.medicine_name || batch.medicine_sku}</td>
                    <td className="mono">{batch.batch_number}</td>
                    <td>
                      {batch.quantity_on_hand} {batch.medicine_unit || ""}
                    </td>
                    <td className="mono">{batch.expiry_date}</td>
                    <td>
                      <span
                        className={
                          batch.status === "EXPIRED"
                            ? "badge badge--danger"
                            : "badge badge--success"
                        }
                      >
                        {batch.status}
                      </span>
                    </td>
                    <td>
                      <span className="badge badge--warning">Simulated</span>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}
