/**
 * parseMessage.ts — Restricted markdown-lite renderer for message content.
 *
 * Security model:
 *   1. escapeHtml()       — neutralise any raw HTML in user input.
 *   2. applyMarkdownLite() — apply the 5 allowed inline transformations.
 *   3. linkify()           — wrap http(s)/mailto URLs in <a> tags.
 *   4. DOMPurify.sanitize() — final allowlist-based XSS sanitisation gate.
 *
 * DOMPurify is loaded lazily via require() to avoid a top-level ESM/CJS
 * mismatch and because it requires a browser DOM (window/document).
 *
 * References: Frontend Spec §5, REQ-MSG-005.
 */

/**
 * Allowed HTML tags after step 4 (Frontend Spec §5 allowlist).
 * Do NOT add tags without a spec change — every addition expands the XSS
 * attack surface.
 */
const DOMPURIFY_CONFIG = {
  ALLOWED_TAGS: ["strong", "em", "s", "code", "a", "br"],
  ALLOWED_ATTR: ["href", "target", "rel"],
  FORCE_BODY: false,
};

/**
 * URL regex — matches http://, https://, and mailto: only.
 * Explicitly excludes javascript:, data:, file://, and any other protocol
 * that could be abused for XSS or local file access.
 */
const URL_REGEX = /(?:https?:\/\/|mailto:)[^\s<>"']+/g;

// ---------------------------------------------------------------------------
// Step 1: HTML entity escaping
// ---------------------------------------------------------------------------

/** Escape raw HTML entities so user-supplied `<`, `>`, `&`, etc. are inert. */
function escapeHtml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#x27;");
}

// ---------------------------------------------------------------------------
// Step 2: Markdown-lite transforms
// ---------------------------------------------------------------------------

/**
 * Apply the five restricted inline transformations after HTML escaping.
 * Patterns match only within a single line (no `\n` inside delimiters) to
 * prevent runaway matches across paragraph boundaries.
 */
function applyMarkdownLite(escaped: string): string {
  return escaped
    .replace(/\*([^*\n]+)\*/g, "<strong>$1</strong>") // *bold*
    .replace(/_([^_\n]+)_/g, "<em>$1</em>") // _italic_
    .replace(/~([^~\n]+)~/g, "<s>$1</s>") // ~strikethrough~
    .replace(/`([^`\n]+)`/g, "<code>$1</code>") // `code`
    .replace(/\n/g, "<br>"); // newline → <br>
}

// ---------------------------------------------------------------------------
// Step 3: Linkification
// ---------------------------------------------------------------------------

/**
 * Wrap detected URLs in safe anchor tags.
 *
 * At this point the input has already been HTML-escaped, so any `&` in a URL
 * is already `&amp;`. We must NOT re-escape the URL in the href attribute
 * because that would double-encode it. The href value is already safe because:
 *   - The URL_REGEX only matches http/https/mailto protocols.
 *   - `target="_blank"` is paired with `rel="noopener noreferrer"` to
 *     prevent tab-napping.
 *   - DOMPurify in step 4 will remove any href that still manages to start
 *     with `javascript:` after our regex match.
 *
 * BUG FIX — markdown-lite mangled URLs.
 *
 * The original pipeline ran `applyMarkdownLite()` BEFORE `linkify()`. URLs
 * routinely contain the exact characters the markdown-lite transforms treat
 * as delimiters — most commonly underscores in slugs
 * (`https://example.com/my_page_name`), but also `*`, `~`, and backticks.
 * Because the regexes are global and see no difference between "text" and
 * "part of a URL", a link like `https://a.com/x_y_z` had its middle
 * `_y_` matched by the italic rule and rewritten to `x<em>y</em>z`,
 * corrupting the link before it ever reached `linkify()` — the anchor tag's
 * href and visible text would both be broken.
 *
 * Fix: replace URLs with inert placeholder tokens first, run the markdown-lite
 * transforms on the remainder of the text (which can no longer touch the
 * URLs), then swap the placeholders for real anchor tags.
 */
function protectUrls(escaped: string): { text: string; urls: string[] } {
  const urls: string[] = [];
  const text = escaped.replace(URL_REGEX, (url) => {
    const token = `\u0000LINK${urls.length}\u0000`;
    urls.push(url);
    return token;
  });
  return { text, urls };
}

function restoreUrls(html: string, urls: string[]): string {
  return html.replace(/\u0000LINK(\d+)\u0000/g, (_match, idx: string) => {
    const url = urls[Number(idx)];
    return `<a href="${url}" target="_blank" rel="noopener noreferrer">${url}</a>`;
  });
}

// ---------------------------------------------------------------------------
/**
 * FIX QA-D38 (post-QA-pass correction, critical): DOMPurify was previously
 * loaded via a runtime `require("dompurify")` call inside
 * parseMessageContent(), specifically to dodge an ESM/CJS interop issue
 * under Next 14's webpack dev server. That workaround itself broke under
 * Next 16's dev bundler (Turbopack, now the default for `next dev`) --
 * confirmed live via Playwright: `require("dompurify").default` was
 * `undefined` in the browser, so every single sent-or-received message
 * crashed the render with "Cannot read properties of undefined (reading
 * 'sanitize')". The regression traces back to the same Next 14->16
 * dependency-CVE upgrade as the async-params bug elsewhere in this pass.
 *
 * A normal static ESM import is both simpler and more robust here: Next's
 * bundler (webpack or Turbopack) handles the CJS/ESM interop correctly for
 * a real `import` statement -- it's specifically *runtime* `require()`
 * calls inside client bundles that are fragile across bundler versions.
 * DOMPurify's package is safe to import at module scope in SSR (it
 * self-detects the absence of `window` and stays inert until actually
 * called), so this doesn't reintroduce the SSR issue FIX #18 originally
 * addressed -- parseMessageContent() still only *calls* `.sanitize()`
 * behind the existing `typeof window === "undefined"` guard below.
 */
import DOMPurify from "dompurify";

// Step 4: DOMPurify sanitisation + public API
// ---------------------------------------------------------------------------

/**
 * Parse a raw message string and return safe HTML ready for
 * `dangerouslySetInnerHTML`.
 *
 * FIX #18 — SSR returned an empty string.
 * The previous implementation returned `""` when `typeof window ===
 * "undefined"`, which meant server-rendered message content was always blank.
 * Since MessageBubble is a Client Component the practical impact was limited,
 * but any future RSC rendering of message text would silently show nothing.
 *
 * Fix: steps 1–3 are pure string transforms with no DOM dependency and run
 * in both environments. Step 4 (DOMPurify) is only applied in the browser
 * where the DOM is available; in SSR the output of step 3 is returned
 * directly. The output of steps 1–3 is already safe from raw HTML injection
 * because step 1 escapes all HTML entities before any tags are introduced.
 */
export function parseMessageContent(raw: string): string {
  if (!raw) return "";

  const escaped = escapeHtml(raw);
  // Pull URLs out into inert placeholders BEFORE markdown-lite runs, so `_`,
  // `*`, `~`, and backtick characters inside URLs are never mistaken for
  // markdown delimiters. See protectUrls()/restoreUrls() for details.
  const { text: protectedText, urls } = protectUrls(escaped);
  const withMarkdown = applyMarkdownLite(protectedText);
  const withLinks = restoreUrls(withMarkdown, urls);

  // In SSR (no DOM), return the output of steps 1–3. This is safe because
  // escapeHtml() neutralised all raw HTML before any tags were introduced.
  if (typeof window === "undefined") return withLinks;

  // In the browser, run DOMPurify as a final XSS gate.
  return DOMPurify.sanitize(withLinks, DOMPURIFY_CONFIG);
}

/**
 * Return a `dangerouslySetInnerHTML`-compatible object.
 *
 * Usage:
 *   <p dangerouslySetInnerHTML={messageHtml(msg.content)} />
 *
 * This is always safe because every byte of the string has passed through
 * escapeHtml() + DOMPurify before reaching React's renderer.
 * Callers MUST NOT call dangerouslySetInnerHTML on raw, un-parsed input.
 */
export function messageHtml(raw: string): { __html: string } {
  return { __html: parseMessageContent(raw) };
}
