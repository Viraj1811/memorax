/**
 * Environment-derived configuration.
 *
 * NEXT_PUBLIC_* variables are inlined at build time and visible to the browser,
 * so they must never contain secrets.
 */

export const DEFAULT_API_BASE_URL = "http://localhost:8000";
export const API_PREFIX = "/api/v1";

export function normalizeBaseUrl(raw: string | undefined): string {
  const value = raw?.trim() || DEFAULT_API_BASE_URL;
  let url: URL;
  try {
    url = new URL(value);
  } catch {
    throw new Error(`NEXT_PUBLIC_API_BASE_URL is not a valid URL: "${value}"`);
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") {
    throw new Error(`NEXT_PUBLIC_API_BASE_URL must use http or https, got "${url.protocol}"`);
  }
  return url.origin + url.pathname.replace(/\/+$/, "");
}

export const API_BASE_URL = normalizeBaseUrl(process.env.NEXT_PUBLIC_API_BASE_URL);
