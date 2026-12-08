import type { ReadinessResponse } from "@/types/api";

export type ConnectionState = "checking" | "connected" | "degraded" | "unreachable";

/**
 * Pure rule for the overall backend state:
 * - unreachable: the liveness call failed
 * - connected: API alive and readiness reports ready
 * - degraded: API alive but the database or migrations are not ready
 */
export function deriveConnectionState(
  healthOk: boolean,
  readiness: ReadinessResponse | null,
): Exclude<ConnectionState, "checking"> {
  if (!healthOk) return "unreachable";
  return readiness?.status === "ready" ? "connected" : "degraded";
}
