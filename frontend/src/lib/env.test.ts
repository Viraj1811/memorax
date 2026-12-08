import { describe, expect, it } from "vitest";

import { DEFAULT_API_BASE_URL, normalizeBaseUrl } from "@/lib/env";

describe("normalizeBaseUrl", () => {
  it("falls back to the default when unset or blank", () => {
    expect(normalizeBaseUrl(undefined)).toBe(DEFAULT_API_BASE_URL);
    expect(normalizeBaseUrl("   ")).toBe(DEFAULT_API_BASE_URL);
  });

  it("removes trailing slashes", () => {
    expect(normalizeBaseUrl("https://api.example.com/")).toBe("https://api.example.com");
    expect(normalizeBaseUrl("https://api.example.com/base//")).toBe("https://api.example.com/base");
  });

  it("rejects invalid URLs", () => {
    expect(() => normalizeBaseUrl("not a url")).toThrow(/not a valid URL/);
  });

  it("rejects non-http protocols", () => {
    expect(() => normalizeBaseUrl("ftp://example.com")).toThrow(/http or https/);
  });
});
