import assert from "node:assert/strict";
import test from "node:test";

import { askCopilot, fetchCopilotStatus } from "../src/api/client.js";

test("Copilot frontend API helpers send grounded ask payload and fetch status", async () => {
  const calls = [];
  const originalFetch = globalThis.fetch;

  globalThis.fetch = async (url, init) => {
    calls.push({ url, init });
    return {
      ok: true,
      json: async () => ({
        provider_mode: "grounded_local_engine",
        answer: "Grounded answer",
      }),
    };
  };

  try {
    await fetchCopilotStatus();
    assert.ok(calls[0].url.endsWith("/copilot/status"));

    await askCopilot({
      question: "Which facilities have the highest stockout risk?",
      history: [{ role: "user", content: "Previous question" }],
      facilityId: "5",
      medicineId: "2",
    });

    assert.ok(calls[1].url.endsWith("/copilot/ask"));
    assert.equal(calls[1].init.method, "POST");
    const sentBody = JSON.parse(calls[1].init.body);
    assert.equal(sentBody.facility_id, 5);
    assert.equal(sentBody.medicine_id, 2);
    assert.equal(sentBody.history.length, 1);
  } finally {
    globalThis.fetch = originalFetch;
  }
});
