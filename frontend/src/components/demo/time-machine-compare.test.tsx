import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import TimeMachinePage from "@/app/time-machine/page";
import { ToastProvider } from "@/components/ui/toast";
import { api } from "@/lib/api-client";

vi.mock("@/components/auth/auth-guard", () => ({
  AuthGuard: ({ children }: { children: (session: { apiKey: string }) => ReactNode }) => (
    <>{children({ apiKey: "mx_audit_key" })}</>
  ),
}));

vi.mock("@/lib/api-client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api-client")>();
  return {
    ...actual,
    api: {
      ...actual.api,
      getSnapshot: vi.fn(),
      getTimeline: vi.fn(),
      compareSnapshots: vi.fn(),
    },
  };
});

describe("TimeMachinePage known_at compare regression", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.getSnapshot).mockResolvedValue({
      workspace_id: "ws-1",
      valid_at: "2026-12-01T00:00:00Z",
      known_at: null,
      total: 0,
      items: [],
      interpreted_query: null,
    } as never);
    vi.mocked(api.getTimeline).mockResolvedValue({
      workspace_id: "ws-1",
      total: 0,
      entries: [],
    } as never);
    vi.mocked(api.compareSnapshots).mockResolvedValue({
      workspace_id: "ws-1",
      summary: { added_count: 1, changed_count: 0, removed_count: 0, unchanged_count: 0 },
      added: [],
      changed: [],
      removed: [],
    } as never);
  });

  it("includes required from_valid_at and to_valid_at when comparing in known_at mode", async () => {
    render(
      <ToastProvider>
        <TimeMachinePage />
      </ToastProvider>,
    );

    await waitFor(() => {
      expect(api.getSnapshot).toHaveBeenCalled();
    });

    fireEvent.change(screen.getByLabelText("Temporal mode"), { target: { value: "known_at" } });
    fireEvent.change(screen.getByLabelText("From timestamp"), {
      target: { value: "2026-12-01T10:00" },
    });
    fireEvent.change(screen.getByLabelText("To timestamp"), {
      target: { value: "2026-12-03T10:00" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Compare Snapshots/i }));

    await waitFor(() => {
      expect(api.compareSnapshots).toHaveBeenCalledTimes(1);
    });

    const params = vi.mocked(api.compareSnapshots).mock.calls[0]?.[1];
    expect(params?.from_valid_at).toBeTruthy();
    expect(params?.to_valid_at).toBeTruthy();
    expect(params?.from_known_at).toBe(new Date("2026-12-01T10:00").toISOString());
    expect(params?.to_known_at).toBe(new Date("2026-12-03T10:00").toISOString());
  });
});
