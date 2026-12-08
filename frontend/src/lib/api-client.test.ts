import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, api, apiRequest } from "@/lib/api-client";
import { API_BASE_URL } from "@/lib/env";

const fetchMock = vi.fn<typeof fetch>();

function jsonResponse(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("apiRequest", () => {
  it("calls the versioned URL and returns parsed JSON", async () => {
    const body = { status: "ok", service: "MemoraX API", version: "0.1.0", environment: "test", timestamp: "t" };
    fetchMock.mockResolvedValueOnce(jsonResponse(body));

    await expect(api.getHealth()).resolves.toEqual(body);

    const [url, init] = fetchMock.mock.calls[0] ?? [];
    expect(url).toBe(`${API_BASE_URL}/api/v1/health`);
    expect((init?.headers as Record<string, string>).Accept).toBe("application/json");
  });

  it("sends the API key as a Bearer token", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse({ ok: true }));
    await apiRequest("/workspaces/current", { apiKey: "mx_secret" });
    const [, init] = fetchMock.mock.calls[0] ?? [];
    expect((init?.headers as Record<string, string>).Authorization).toBe("Bearer mx_secret");
  });

  it("converts the backend error envelope into an ApiError", async () => {
    fetchMock.mockResolvedValueOnce(
      jsonResponse(
        { error: { code: "not_found", message: "Nothing here.", details: null, request_id: "abc123" } },
        404,
      ),
    );

    const error = await apiRequest("/missing").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      status: 404,
      code: "not_found",
      message: "Nothing here.",
      requestId: "abc123",
    });
  });

  it("falls back to a generic ApiError for non-envelope failures", async () => {
    fetchMock.mockResolvedValueOnce(new Response("Bad gateway", { status: 502 }));
    await expect(apiRequest("/health")).rejects.toMatchObject({ status: 502, code: "http_502" });
  });

  it("reports network failures as network_error", async () => {
    fetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    await expect(apiRequest("/health")).rejects.toMatchObject({ status: 0, code: "network_error" });
  });

  it("reports timeouts as timeout", async () => {
    fetchMock.mockImplementationOnce(
      (_url, init) =>
        new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")));
        }),
    );
    await expect(apiRequest("/health", { timeoutMs: 10 })).rejects.toMatchObject({ code: "timeout" });
  });

  it("propagates caller cancellation without wrapping it", async () => {
    const controller = new AbortController();
    fetchMock.mockImplementationOnce(
      (_url, init) =>
        new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")));
        }),
    );
    const pending = apiRequest("/health", { signal: controller.signal });
    controller.abort();
    await expect(pending).rejects.toMatchObject({ name: "AbortError" });
  });

  it("rejects successful responses that are not JSON", async () => {
    fetchMock.mockResolvedValueOnce(new Response("<html></html>", { status: 200 }));
    await expect(apiRequest("/health")).rejects.toMatchObject({ code: "invalid_response" });
  });
});

describe("api.getReadiness", () => {
  it("returns the body of a 503 instead of throwing", async () => {
    const body = {
      status: "not_ready",
      timestamp: "t",
      checks: {
        database: { status: "ok", detail: null, latency_ms: 2 },
        migrations: { status: "not_initialized", detail: "Run migrations", latency_ms: null, current_revision: null, head_revision: "0001" },
      },
    };
    fetchMock.mockResolvedValueOnce(jsonResponse(body, 503));
    await expect(api.getReadiness()).resolves.toEqual(body);
  });

  it("still throws for other failures", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse({ error: { code: "internal_error", message: "boom" } }, 500));
    await expect(api.getReadiness()).rejects.toMatchObject({ status: 500, code: "internal_error" });
  });
});
