"use client";

import { useBackendStatus } from "@/components/status/backend-status-provider";
import type { ConnectionState } from "@/lib/connection-state";
import { cn } from "@/lib/utils";

const PILL: Record<ConnectionState, { label: string; dot: string }> = {
  checking: { label: "Checking backend", dot: "bg-muted-foreground/50 animate-pulse" },
  connected: { label: "Backend connected", dot: "bg-success" },
  degraded: { label: "Backend degraded", dot: "bg-warning" },
  unreachable: { label: "Backend unreachable", dot: "bg-destructive" },
};

export function ConnectionPill() {
  const { state } = useBackendStatus();
  const { label, dot } = PILL[state];

  return (
    <div
      role="status"
      className="flex items-center gap-2 rounded-full border bg-card px-3 py-1 text-xs font-medium"
    >
      <span className={cn("h-2 w-2 rounded-full", dot)} aria-hidden="true" />
      <span className="hidden sm:inline">{label}</span>
      <span className="sr-only sm:hidden">{label}</span>
    </div>
  );
}
