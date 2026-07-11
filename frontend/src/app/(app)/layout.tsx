import type { Metadata } from "next";
import { ConversationList } from "@/components/conversations/ConversationList";

export const metadata: Metadata = { title: "Samvad" };

/**
 * App layout (authenticated).
 *
 * Desktop: fixed sidebar (w-80) + fluid right pane.
 * Mobile: sidebar OR chat pane, switching via route navigation (no CSS tricks —
 * the sidebar page and chat page each occupy 100vw at sm and below).
 */
export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex h-screen overflow-hidden bg-bg-app">
      {/* Sidebar — hidden on mobile when a chat is open (handled by child route) */}
      <div className="hidden w-80 shrink-0 md:flex md:flex-col">
        <ConversationList />
      </div>

      {/* Right pane */}
      <div className="flex flex-1 flex-col overflow-hidden">
        {children}
      </div>
    </div>
  );
}
