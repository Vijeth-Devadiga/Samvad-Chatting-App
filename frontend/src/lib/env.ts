/**
 * Centralized environment access. Reading `process.env.NEXT_PUBLIC_*` directly
 * all over the codebase makes typos invisible until runtime; this module fails
 * fast at import time instead.
 */
function requireEnv(name: string, value: string | undefined): string {
  if (!value) {
    throw new Error(
      `Missing required environment variable "${name}". Copy .env.example to .env.local and fill it in.`,
    );
  }
  return value.replace(/\/+$/, ""); // strip trailing slash for safe concatenation
}

export const env = {
  apiBaseUrl: requireEnv(
    "NEXT_PUBLIC_API_BASE_URL",
    process.env.NEXT_PUBLIC_API_BASE_URL,
  ),
  wsBaseUrl: requireEnv(
    "NEXT_PUBLIC_WS_BASE_URL",
    process.env.NEXT_PUBLIC_WS_BASE_URL,
  ),
  useMocks: process.env.NEXT_PUBLIC_USE_MOCKS === "true",
} as const;
