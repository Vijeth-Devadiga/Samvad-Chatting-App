import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { ChatView } from "@/components/chat/ChatView";

interface ChatPageProps {
  params: Promise<{ id: string }>;
}

/**
 * Validate that a string is a well-formed UUID v4.
 *
 * FIX #15 — The route param was previously passed directly to the API without
 * any validation. A crafted URL like `/chat/../../../../settings` or
 * `/chat/<script>alert(1)</script>` would reach the `getConversation()` API
 * call, which could:
 *   - Trigger unexpected API path traversal if the fetch URL is constructed
 *     naively (e.g., template literals without encoding).
 *   - Produce confusing/leaky error states in the UI.
 *
 * Enforcing UUID format here means the API is only ever called with a valid
 * identifier, and invalid URLs get a clean 404 page immediately.
 */
const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

function isValidConversationId(id: string): boolean {
  return UUID_RE.test(id);
}

export async function generateMetadata({
  params,
}: ChatPageProps): Promise<Metadata> {
  const { id } = await params;
  if (!isValidConversationId(id)) return { title: "Not Found" };
  return { title: "Chat" };
}

/**
 * FIX QA-D35 (post-QA-pass correction, critical): `params` was destructured
 * and read synchronously (`params.id`) -- Next.js 15+ made route `params`
 * (and `searchParams`) asynchronous (a Promise), as part of its "Dynamic
 * APIs are Asynchronous" migration. This codebase was upgraded from Next
 * 14 to Next 16 as part of a dependency-CVE remediation pass, and this
 * call site (along with src/app/join/[token]/page.tsx) was missed. The
 * practical effect, confirmed live via Playwright: `params.id` was
 * `undefined` on every single chat page visit (reading `.id` off a
 * pending Promise object), `isValidConversationId(undefined)` failed the
 * regex test, and `notFound()` fired unconditionally -- every
 * conversation, freshly created or not, rendered a 404 instead of the
 * chat view. This is, in effect, "you can never actually open a
 * conversation," on top of (and independent from) the send-message path
 * fix elsewhere in this pass.
 */
export default async function ChatPage({ params }: ChatPageProps) {
  const { id } = await params;
  if (!isValidConversationId(id)) {
    // Renders the nearest not-found.tsx with a 404 status.
    notFound();
  }

  // `key` forces a full remount of ChatView (and everything under it) when the
  // conversation id changes. Next.js App Router reuses the same page component
  // instance across dynamic-segment navigations (e.g. /chat/A -> /chat/B), so
  // without this key, ChatView's local state (replyTo, editTarget,
  // deleteTarget, confirm dialogs) and MessageInput's per-conversation text
  // state would leak from the previous conversation into the next one — for
  // example, showing a "replying to" banner for a message in a chat you no
  // longer have open, or saving conversation A's unsent draft text over
  // conversation B's actual draft.
  return <ChatView key={id} conversationId={id} />;
}
