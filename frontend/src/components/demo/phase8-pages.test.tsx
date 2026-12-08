import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import LandingPage from "@/app/page";
import { AuthProvider } from "@/components/auth/auth-provider";
import { GuidedDemoPanel } from "@/components/demo/guided-demo";
import { ToastProvider } from "@/components/ui/toast";
import { api } from "@/lib/api-client";

vi.mock("@/components/status/connection-pill", () => ({
  ConnectionPill: () => <span>Connected</span>,
}));
vi.mock("@/components/layout/theme-toggle", () => ({
  ThemeToggle: () => <button type="button">Theme</button>,
}));

vi.mock("@/lib/api-client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api-client")>();
  return {
    ...actual,
    api: {
      ...actual.api,
      createMemory: vi.fn(),
      createGraphRelationship: vi.fn(),
      appendMemoryVersion: vi.fn(),
      ingestAgentMemory: vi.fn(),
      retrieveAgentMemory: vi.fn(),
      getAnalytics: vi.fn(),
      listResolutions: vi.fn(),
    },
  };
});

describe("Phase 8 Landing Page and Interactive Guided Demo", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders landing sections and Launch Application button", () => {
    render(<LandingPage />);
    expect(screen.getByText("The Problem")).toBeInTheDocument();
    expect(screen.getByText("The Solution")).toBeInTheDocument();
    expect(screen.getByText("Key Innovations")).toBeInTheDocument();
    expect(screen.getByText("System Architecture")).toBeInTheDocument();
    expect(screen.getByText("Real-World Applications")).toBeInTheDocument();
    const launchLinks = screen.getAllByRole("link", { name: /Launch Application/i });
    expect(launchLinks.length).toBeGreaterThanOrEqual(1);
    expect(launchLinks[0]).toHaveAttribute("href", "/dashboard");
  });

  it("executes real backend API operations in the Guided Demo", async () => {
    vi.mocked(api.createMemory)
      .mockResolvedValueOnce({ id: "mem-auth", row_version: 1 } as never)
      .mockResolvedValueOnce({ id: "mem-edge", row_version: 1 } as never)
      .mockResolvedValueOnce({ id: "mem-stg", row_version: 1 } as never);
    vi.mocked(api.createGraphRelationship).mockResolvedValueOnce({ id: "rel-1" } as never);
    vi.mocked(api.appendMemoryVersion).mockResolvedValueOnce({ id: "mem-auth", row_version: 2 } as never);
    vi.mocked(api.ingestAgentMemory).mockResolvedValueOnce({ id: "ing-1" } as never);
    vi.mocked(api.retrieveAgentMemory).mockResolvedValueOnce({
      citations: [{ memory_id: "mem-auth" }],
      certainty_level: "disputed",
      conflicts: [{ id: "conf-1" }],
      impact_analysis: { direct_impact_count: 1 },
    } as never);

    const onCompleted = vi.fn();
    render(
      <ToastProvider>
        <AuthProvider>
          <GuidedDemoPanel apiKey="mx_demo_key" onCompleted={onCompleted} />
        </AuthProvider>
      </ToastProvider>,
    );

    expect(screen.getByText("Synthetic Dataset")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Run Live Demo Flow/i }));

    await waitFor(() => {
      expect(screen.getByText(/4\. Live Retrieval Verification:/)).toBeInTheDocument();
    });
    expect(api.createMemory).toHaveBeenCalledTimes(3);
    expect(api.createGraphRelationship).toHaveBeenCalledTimes(1);
    expect(api.appendMemoryVersion).toHaveBeenCalledTimes(1);
    expect(api.ingestAgentMemory).toHaveBeenCalledTimes(1);
    expect(api.retrieveAgentMemory).toHaveBeenCalledTimes(1);
    expect(onCompleted).toHaveBeenCalledTimes(1);
  });
});
