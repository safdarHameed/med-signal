/**
 * Validated public environment configuration.
 *
 * NEXT_PUBLIC_* values are inlined at build time, so each must be referenced
 * by its literal name (not via a dynamic key) for Next.js to substitute it.
 */
const DEFAULT_API_BASE_URL = "http://localhost:8000/api/v1";

function parseUrl(name: string, value: string | undefined, fallback: string): string {
  const raw = (value ?? "").trim() || fallback;
  try {
    const url = new URL(raw);
    if (url.protocol !== "http:" && url.protocol !== "https:") {
      throw new Error("unsupported protocol");
    }
    return url.toString().replace(/\/+$/, "");
  } catch {
    throw new Error(`Invalid ${name}: "${raw}" must be an absolute http(s) URL.`);
  }
}

export const env = {
  apiBaseUrl: parseUrl(
    "NEXT_PUBLIC_API_BASE_URL",
    process.env.NEXT_PUBLIC_API_BASE_URL,
    DEFAULT_API_BASE_URL,
  ),
} as const;
