import { describe, expect, it } from "vitest";

import { deriveConnectionState } from "@/lib/connection-state";
import type { ReadinessResponse } from "@/types/api";

function readiness(status: ReadinessResponse["status"]): ReadinessResponse {
  return {
    status,
    timestamp: "2026-12-02T00:00:00Z",
    checks: {
      database: { status: "ok", detail: null, latency_ms: 1 },
      migrations: { status: "ok", detail: null, latency_ms: null, current_revision: "0001", head_revision: "0001" },
    },
  };
}

describe("deriveConnectionState", () => {
  it("is unreachable when the liveness call failed", () => {
    expect(deriveConnectionState(false, null)).toBe("unreachable");
    expect(deriveConnectionState(false, readiness("ready"))).toBe("unreachable");
  });

  it("is connected only when readiness is ready", () => {
    expect(deriveConnectionState(true, readiness("ready"))).toBe("connected");
  });

  it("is degraded when the API is alive but not ready", () => {
    expect(deriveConnectionState(true, readiness("not_ready"))).toBe("degraded");
    expect(deriveConnectionState(true, null)).toBe("degraded");
  });
});
