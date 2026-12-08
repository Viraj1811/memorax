"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { ApiError, api } from "@/lib/api-client";
import { deriveConnectionState, type ConnectionState } from "@/lib/connection-state";
import type { HealthResponse, ReadinessResponse } from "@/types/api";

const POLL_INTERVAL_MS = 30_000;

export interface BackendSnapshot {
  state: ConnectionState;
  health: HealthResponse | null;
  readiness: ReadinessResponse | null;
  /** Round-trip time of the liveness request, measured in the browser. */
  latencyMs: number | null;
  checkedAt: Date | null;
  error: ApiError | null;
  isRefreshing: boolean;
}

interface BackendStatusContextValue extends BackendSnapshot {
  refresh: () => Promise<void>;
}

const INITIAL_SNAPSHOT: BackendSnapshot = {
  state: "checking",
  health: null,
  readiness: null,
  latencyMs: null,
  checkedAt: null,
  error: null,
  isRefreshing: false,
};

const BackendStatusContext = createContext<BackendStatusContextValue | null>(null);

function asApiError(reason: unknown): ApiError {
  if (reason instanceof ApiError) return reason;
  return new ApiError({
    status: 0,
    code: "network_error",
    message: reason instanceof Error ? reason.message : "Unknown error while contacting the backend.",
  });
}

async function timed<T>(call: () => Promise<T>): Promise<{ value: T; ms: number }> {
  const started = performance.now();
  const value = await call();
  return { value, ms: Math.round(performance.now() - started) };
}

export function BackendStatusProvider({ children }: { children: ReactNode }) {
  const [snapshot, setSnapshot] = useState<BackendSnapshot>(INITIAL_SNAPSHOT);
  const controllerRef = useRef<AbortController | null>(null);

  const refresh = useCallback(async () => {
    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;
    const { signal } = controller;

    setSnapshot((previous) => ({ ...previous, isRefreshing: true }));

    const [healthResult, readinessResult] = await Promise.allSettled([
      timed(() => api.getHealth({ signal })),
      api.getReadiness({ signal }),
    ]);
    if (signal.aborted) return;

    const health = healthResult.status === "fulfilled" ? healthResult.value.value : null;
    const readiness = readinessResult.status === "fulfilled" ? readinessResult.value : null;
    const failure =
      healthResult.status === "rejected"
        ? asApiError(healthResult.reason)
        : readinessResult.status === "rejected"
          ? asApiError(readinessResult.reason)
          : null;

    setSnapshot({
      state: deriveConnectionState(health !== null, readiness),
      health,
      readiness,
      latencyMs: healthResult.status === "fulfilled" ? healthResult.value.ms : null,
      checkedAt: new Date(),
      error: failure,
      isRefreshing: false,
    });
  }, []);

  useEffect(() => {
    void refresh();
    const interval = window.setInterval(() => void refresh(), POLL_INTERVAL_MS);
    return () => {
      window.clearInterval(interval);
      controllerRef.current?.abort();
    };
  }, [refresh]);

  const value = useMemo(() => ({ ...snapshot, refresh }), [snapshot, refresh]);

  return <BackendStatusContext.Provider value={value}>{children}</BackendStatusContext.Provider>;
}

export function useBackendStatus(): BackendStatusContextValue {
  const context = useContext(BackendStatusContext);
  if (!context) {
    throw new Error("useBackendStatus must be used inside <BackendStatusProvider>");
  }
  return context;
}
