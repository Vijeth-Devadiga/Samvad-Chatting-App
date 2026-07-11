import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { ChatView } from "@/components/chat/ChatView";

interface ChatPageProps {
  params: { id: string };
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
  if (!isValidConversationId(params.id)) return { title: "Not Found" };
  return { title: "Chat" };
}

export default function ChatPage({ params }: ChatPageProps) {
  if (!isValidConversationId(params.id)) {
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
  return <ChatView key={params.id} conversationId={params.id} />;
}
