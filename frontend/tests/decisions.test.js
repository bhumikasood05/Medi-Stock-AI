import assert from "node:assert/strict";
import test from "node:test";

import {
  apiRequest,
  fetchDecisionActions,
  fetchProcurementRecommendations,
  fetchRedistributionRecommendations,
} from "../src/api/client.js";
import {
  getSliceCountBadge,
  isAbortError,
  normalizeActionsResponse,
  normalizeProcurementResponse,
  normalizeRedistributionResponse,
} from "../src/utils/decisionHelpers.js";

test("normalizeRedistributionResponse unwraps API pagination and unit totals", () => {
  const sample = {
    total: 38,
    skip: 0,
    limit: 100,
    total_recommended_units: 8118,
    items: [
      {
        recommendation_id: "REDIST-2-6-4-16",
        recommended_quantity: 42,
      },
    ],
  };

  const normalized = normalizeRedistributionResponse(sample);
  assert.equal(normalized.total, 38);
  assert.equal(normalized.totalRecommendedUnits, 8118);
  assert.equal(normalized.items.length, 1);
});

test("normalizeProcurementResponse handles totals and missing optional fields safely", () => {
  const sample = {
    total: 39,
    total_recommended_units: 25351,
    total_estimated_cost_usd: 8939.73,
    items: [{ recommendation_id: "PROC-1-1", recommended_order_quantity: 100 }],
  };
  const normalized = normalizeProcurementResponse(sample);
  assert.equal(normalized.total, 39);
  assert.equal(normalized.totalRecommendedUnits, 25351);
  assert.equal(normalized.totalEstimatedCostUsd, 8939.73);

  const empty = normalizeProcurementResponse(null);
  assert.equal(empty.total, 0);
  assert.equal(empty.totalRecommendedUnits, 0);
  assert.equal(empty.totalEstimatedCostUsd, 0);
  assert.deepEqual(empty.items, []);
});

test("normalizeActionsResponse counts approved and rejected entries separately", () => {
  const normalized = normalizeActionsResponse({
    total: 3,
    items: [
      { id: 1, status: "APPROVED" },
      { id: 2, status: "REJECTED" },
      { id: 3, status: "APPROVED" },
    ],
  });
  assert.equal(normalized.total, 3);
  assert.equal(normalized.approvedCount, 2);
  assert.equal(normalized.rejectedCount, 1);
});

test("getSliceCountBadge separates loading, error, and loaded states", () => {
  assert.equal(getSliceCountBadge({ loading: true, error: "" }, 0), "...");
  assert.equal(getSliceCountBadge({ loading: false, error: "Network fail" }, 0), "!");
  assert.equal(getSliceCountBadge({ loading: false, error: "" }, 38), 38);
});

test("Decision Center API helpers build expected query strings and parse errors", async () => {
  const calls = [];
  const originalFetch = globalThis.fetch;

  globalThis.fetch = async (url, init) => {
    calls.push({ url, init });
    return {
      ok: true,
      json: async () => ({ total: 2, items: [{ id: 1 }, { id: 2 }] }),
    };
  };

  try {
    const red = await fetchRedistributionRecommendations({
      limit: 5,
      medicineId: 4,
      urgency: "Critical",
    });
    assert.equal(red.total, 2);
    assert.ok(
      calls[0].url.endsWith(
        "/decisions/redistribution?skip=0&limit=5&safety_stock_days=14&medicine_id=4&urgency=Critical"
      )
    );

    await fetchProcurementRecommendations({ limit: 5, facilityId: 3 });
    assert.ok(
      calls[1].url.endsWith(
        "/decisions/procurement?skip=0&limit=5&target_coverage_days=30&facility_id=3"
      )
    );

    await fetchDecisionActions({ limit: 5 });
    assert.ok(calls[2].url.endsWith("/decisions/actions?skip=0&limit=5"));

    globalThis.fetch = async () => ({
      ok: false,
      status: 500,
      json: async () => ({ detail: "Simulated server failure" }),
    });
    await assert.rejects(
      () => apiRequest("/decisions/redistribution"),
      /Simulated server failure/
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("apiRequest aborts cleanly on timeout or external AbortSignal", async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = (_url, init) =>
    new Promise((_resolve, reject) => {
      init.signal.addEventListener("abort", () => {
        const err = new Error("Aborted");
        err.name = "AbortError";
        reject(err);
      });
    });

  try {
    await assert.rejects(
      () => apiRequest("/decisions/redistribution", { timeoutMs: 25 }),
      /Request timed out/
    );

    const extController = new AbortController();
    const pending = apiRequest("/decisions/actions", {
      signal: extController.signal,
      timeoutMs: 5000,
    });
    extController.abort();
    await assert.rejects(() => pending, (err) => isAbortError(err));
  } finally {
    globalThis.fetch = originalFetch;
  }
});
