import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { BackendSnapshot } from "@/components/status/backend-status-provider";
import { StatusPanel } from "@/components/status/status-panel";
import { ApiError } from "@/lib/api-client";

const snapshot: { current: BackendSnapshot } = {
  current: {
    state: "checking",
    health: null,
    readiness: null,
    latencyMs: null,
    checkedAt: null,
    error: null,
    isRefreshing: false,
  },
};

vi.mock("@/components/status/backend-status-provider", () => ({
  useBackendStatus: () => ({ ...snapshot.current, refresh: vi.fn() }),
}));

describe("StatusPanel", () => {
  it("shows real values when the backend is connected", () => {
    snapshot.current = {
      state: "connected",
      health: { status: "ok", service: "MemoraX API", version: "0.1.0", environment: "development", timestamp: "t" },
      readiness: {
        status: "ready",
        timestamp: "t",
        checks: {
          database: { status: "ok", detail: null, latency_ms: 3.5 },
          migrations: { status: "ok", detail: null, latency_ms: null, current_revision: "0001", head_revision: "0001" },
        },
      },
      latencyMs: 41,
      checkedAt: new Date("2026-12-02T10:00:00Z"),
      error: null,
      isRefreshing: false,
    };
    render(<StatusPanel />);
    expect(screen.getByText("Running")).toBeInTheDocument();
    expect(screen.getByText("Connected")).toBeInTheDocument();
    expect(screen.getByText("Up to date")).toBeInTheDocument();
    expect(screen.getByText(/version 0\.1\.0/)).toBeInTheDocument();
    expect(screen.getByText(/3\.5 ms/)).toBeInTheDocument();
    expect(screen.queryByText("Start the backend")).not.toBeInTheDocument();
  });

  it("explains how to start the backend when it is unreachable", () => {
    snapshot.current = {
      state: "unreachable",
      health: null,
      readiness: null,
      latencyMs: null,
      checkedAt: new Date("2026-12-02T10:00:00Z"),
      error: new ApiError({ status: 0, code: "network_error", message: "Cannot reach the backend." }),
      isRefreshing: false,
    };
    render(<StatusPanel />);
    expect(screen.getByText("Unreachable")).toBeInTheDocument();
    expect(screen.getByText("Cannot reach the backend.")).toBeInTheDocument();
    expect(screen.getByText("Start the backend")).toBeInTheDocument();
  });

  it("flags pending migrations as needing attention", () => {
    snapshot.current = {
      state: "degraded",
      health: { status: "ok", service: "MemoraX API", version: "0.1.0", environment: "development", timestamp: "t" },
      readiness: {
        status: "not_ready",
        timestamp: "t",
        checks: {
          database: { status: "ok", detail: null, latency_ms: 2 },
          migrations: { status: "not_initialized", detail: "Run `alembic upgrade head`.", latency_ms: null, current_revision: null, head_revision: "0001" },
        },
      },
      latencyMs: 20,
      checkedAt: new Date("2026-12-02T10:00:00Z"),
      error: null,
      isRefreshing: false,
    };
    render(<StatusPanel />);
    expect(screen.getByText("Not applied")).toBeInTheDocument();
    expect(screen.getByText(/alembic upgrade head/)).toBeInTheDocument();
  });
});
