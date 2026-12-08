import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AuthGuard } from "@/components/auth/auth-guard";
import { AuthProvider } from "@/components/auth/auth-provider";
import { ToastProvider } from "@/components/ui/toast";
import { ApiError, api } from "@/lib/api-client";

vi.mock("@/lib/api-client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api-client")>();
  return {
    ...actual,
    api: {
      ...actual.api,
      createSession: vi.fn(),
      getSession: vi.fn(),
      deleteSession: vi.fn(),
    },
  };
});

describe("AuthGuard and HttpOnly session handling", () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.sessionStorage.clear();
    vi.clearAllMocks();
    vi.mocked(api.getSession).mockRejectedValue(
      new ApiError({ status: 401, code: "unauthorized", message: "No active session" }),
    );
    vi.mocked(api.deleteSession).mockResolvedValue({ status: "signed_out" });
  });

  it("blocks protected content when unauthenticated and validates key prefix", async () => {
    render(
      <ToastProvider>
        <AuthProvider>
          <AuthGuard>{() => <div>Secret Console Content</div>}</AuthGuard>
        </AuthProvider>
      </ToastProvider>,
    );

    expect(await screen.findByText("Connect to MemoraX Workspace")).toBeInTheDocument();
    expect(screen.queryByText("Secret Console Content")).not.toBeInTheDocument();

    const input = screen.getByLabelText("Workspace API Key");
    fireEvent.change(input, { target: { value: "invalid_prefix" } });
    fireEvent.click(screen.getByRole("button", { name: "Connect Workspace" }));

    expect(await screen.findByText("API key must start with 'mx_'.")).toBeInTheDocument();
    expect(api.createSession).not.toHaveBeenCalled();
  });

  it("exchanges API key for an HttpOnly session without storing raw secret in browser storage", async () => {
    vi.mocked(api.createSession).mockResolvedValueOnce({
      workspace: {
        id: "ws-1",
        name: "Acme Cloud",
        slug: "acme-cloud",
        owner_id: null,
        created_at: "2026-12-01T00:00:00Z",
        updated_at: "2026-12-01T00:00:00Z",
      },
      key_prefix: "mx_validkey1",
      key_role: "admin",
      expires_at: "2026-12-07T23:00:00Z",
      csrf_token: "csrf-token-123",
    });

    render(
      <ToastProvider>
        <AuthProvider>
          <AuthGuard>
            {(session) => <div>Protected Workspace: {session.workspace.name}</div>}
          </AuthGuard>
        </AuthProvider>
      </ToastProvider>,
    );

    const input = await screen.findByLabelText("Workspace API Key");
    fireEvent.change(input, { target: { value: "mx_validkey123456789" } });
    fireEvent.click(screen.getByRole("button", { name: "Connect Workspace" }));

    expect(await screen.findByText("Protected Workspace: Acme Cloud")).toBeInTheDocument();
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.getItem("memorax.workspace.meta.v1")).not.toContain(
      "mx_validkey123456789",
    );

    // Simulate reload with expired/revoked cookie -> shows expired notice.
    vi.mocked(api.getSession).mockRejectedValueOnce(
      new ApiError({ status: 401, code: "unauthorized", message: "Expired" }),
    );

    render(
      <ToastProvider>
        <AuthProvider>
          <AuthGuard>{() => <div>Should Not Render</div>}</AuthGuard>
        </AuthProvider>
      </ToastProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText("Workspace session expired or revoked")).toBeInTheDocument();
    });
  });
});
