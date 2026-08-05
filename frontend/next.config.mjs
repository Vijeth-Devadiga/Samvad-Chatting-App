/** @type {import('next').NextConfig} */

const IS_DEV = process.env.NODE_ENV === "development";

/**
 * FIX #5 — Image hostname was `"**"` (any domain).
 *
 * `"**"` allows Next.js to proxy/optimise images from any origin, which means
 * a crafted message containing a malicious CDN URL could load arbitrary
 * external resources through our domain, masking the true source from
 * browser security policies.
 *
 * The CDN origin is read from an env var so it can differ between staging and
 * production without a code change. In local/mock mode we allow localhost only.
 *
 * To configure: set NEXT_PUBLIC_CDN_HOSTNAME=cdn.yourapp.com in your .env
 */
const cdnHostname = process.env.NEXT_PUBLIC_CDN_HOSTNAME ?? "localhost";

/**
 * FIX #6 — CSP `script-src` included `'unsafe-eval'` unconditionally.
 *
 * `'unsafe-eval'` is required by MSW's service-worker shim in development
 * but is a significant XSS amplifier in production: any injected script that
 * reaches `eval()` gets a free sandbox escape.
 *
 * Fix: only include `'unsafe-eval'` when NODE_ENV === "development".
 * In production the directive is tightened to `'self' 'unsafe-inline'`.
 * `'unsafe-inline'` is still required by Next.js's own inline scripts
 * (hydration bootstrapping) until nonce support is added.
 */
const scriptSrc = IS_DEV
  ? "script-src 'self' 'unsafe-eval' 'unsafe-inline'"
  : "script-src 'self' 'unsafe-inline'";

/**
 * Build the backend connect-src from the API base URL so WebSocket and fetch
 * origins are explicitly whitelisted rather than using the broad `https:`.
 */
const apiOrigin = (
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000"
).replace(/\/api\/v\d.*$/, ""); // strip path, keep scheme+host

const wsOrigin = (
  process.env.NEXT_PUBLIC_WS_BASE_URL ?? "ws://localhost:8000"
).replace(/\/.*$/, "");

// FIX QA-D33 (post-QA-pass correction): this was missing its own
// "connect-src" directive-name prefix (every other *Src variable in this
// file includes its own prefix, e.g. scriptSrc starts with "script-src ") --
// confirmed live via an actual browser console error during this QA pass
// ("The Content-Security-Policy directive name ''self'' contains one or
// more invalid characters"): without the prefix, this segment's first
// token ('self') was parsed as the directive *name* instead of default-src's
// value, which is invalid syntax, so the browser dropped the entire
// connect-src restriction rather than enforcing it -- fetch/WebSocket
// requests were unrestricted by CSP the whole time this was live.
const connectSrc = [
  "connect-src",
  "'self'",
  apiOrigin,
  wsOrigin,
  // Allow wss:// equivalent of the WS origin for production TLS upgrades
  wsOrigin.replace(/^ws:/, "wss:"),
].join(" ");

const nextConfig = {
  // Renamed from experimental.serverComponentsExternalPackages (Next <15) to
  // this top-level key as of Next 15 — required after the Next 16 upgrade
  // (FIX MED-14 / post-audit dependency bump, see requirements/base.txt for
  // the equivalent backend-side CVE remediation).
  serverExternalPackages: ["dompurify"],

  images: {
    remotePatterns: [
      {
        // FIX #5: restrict to the known CDN hostname only.
        protocol: "https",
        hostname: cdnHostname,
      },
      // Allow localhost for development (presigned MinIO / localstack URLs).
      ...(IS_DEV
        ? [{ protocol: "http", hostname: "localhost" }]
        : []),
    ],
  },

  async headers() {
    return [
      {
        source: "/(.*)",
        headers: [
          { key: "X-Content-Type-Options",  value: "nosniff" },
          { key: "X-Frame-Options",         value: "DENY" },
          { key: "X-XSS-Protection",        value: "1; mode=block" },
          { key: "Referrer-Policy",         value: "strict-origin-when-cross-origin" },
          {
            key: "Permissions-Policy",
            value: "camera=(self), microphone=(self), geolocation=(self)",
          },
          {
            key: "Content-Security-Policy",
            value: [
              "default-src 'self'",
              // FIX #6: unsafe-eval only in development.
              scriptSrc,
              "style-src 'self' 'unsafe-inline'",
              "font-src 'self' data:",
              // FIX #5: img-src restricted to known CDN + blob/data for previews.
              `img-src 'self' data: blob: https://${cdnHostname}`,
              `media-src 'self' blob: https://${cdnHostname}`,
              // FIX #5+#6: connect-src scoped to known API and WS origins.
              connectSrc,
              "worker-src 'self' blob:",
              "frame-ancestors 'none'",
            ].join("; "),
          },
        ],
      },
    ];
  },
};

export default nextConfig;
