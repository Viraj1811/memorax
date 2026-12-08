import { cn } from "@/lib/utils";

/** Three offset strata: older memories sit lower and shorter. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className={cn("h-6 w-6", className)}
      fill="none"
      aria-hidden="true"
      focusable="false"
    >
      <rect x="3" y="4" width="18" height="4" rx="1.5" fill="currentColor" />
      <rect x="6" y="10" width="15" height="4" rx="1.5" fill="currentColor" opacity="0.7" />
      <rect x="9" y="16" width="12" height="4" rx="1.5" fill="currentColor" opacity="0.4" />
    </svg>
  );
}
