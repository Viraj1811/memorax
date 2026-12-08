import { Badge } from "@/components/ui/badge";
import type {
  CertaintyLevel,
  ClaimOrigin,
  ConflictStatus,
  ImpactPriority,
  MemoryStatus,
} from "@/types/api";

export function MemoryStatusBadge({ status }: { status: MemoryStatus | string }) {
  switch (status) {
    case "ACTIVE":
      return <Badge variant="success">ACTIVE</Badge>;
    case "PENDING_REVIEW":
      return <Badge variant="warning">PENDING REVIEW</Badge>;
    case "DISPUTED":
    case "INVALIDATED":
    case "REJECTED":
      return <Badge variant="destructive">{status}</Badge>;
    case "HISTORICAL":
      return <Badge variant="secondary">HISTORICAL</Badge>;
    default:
      return <Badge variant="outline">{status}</Badge>;
  }
}

export function ClaimOriginBadge({ origin }: { origin: ClaimOrigin | string }) {
  switch (origin) {
    case "VERIFIED_EVIDENCE":
      return <Badge variant="success">Verified evidence</Badge>;
    case "USER_PROVIDED_CLAIM":
      return <Badge variant="warning">User claim</Badge>;
    case "DISPUTED_EVIDENCE":
      return <Badge variant="destructive">Disputed evidence</Badge>;
    case "AI_GENERATED_INFERENCE":
      return <Badge variant="default">AI inference</Badge>;
    default:
      return <Badge variant="outline">{origin}</Badge>;
  }
}

export function CertaintyBadge({ level }: { level: CertaintyLevel | string }) {
  switch (level) {
    case "grounded":
      return <Badge variant="success">Grounded</Badge>;
    case "partial":
    case "clarification_needed":
      return <Badge variant="warning">{level.replace("_", " ")}</Badge>;
    case "disputed":
    case "insufficient":
      return <Badge variant="destructive">{level}</Badge>;
    default:
      return <Badge variant="outline">{level}</Badge>;
  }
}

export function ConflictStatusBadge({ status }: { status: ConflictStatus | string }) {
  if (status === "OPEN") return <Badge variant="destructive">OPEN</Badge>;
  if (status === "RESOLVED") return <Badge variant="success">RESOLVED</Badge>;
  return <Badge variant="secondary">{status}</Badge>;
}

export function PriorityBadge({ priority }: { priority: ImpactPriority | string }) {
  switch (priority) {
    case "CRITICAL":
      return <Badge variant="destructive">CRITICAL</Badge>;
    case "HIGH":
      return <Badge variant="warning">HIGH</Badge>;
    case "MEDIUM":
      return <Badge variant="default">MEDIUM</Badge>;
    default:
      return <Badge variant="secondary">{priority}</Badge>;
  }
}
