import { MessageSquareDashed } from "lucide-react";

/**
 * Home page (route `/`).
 *
 * On desktop this is the right-pane placeholder when no conversation is open.
 * On mobile the ConversationList is rendered directly (the sidebar panel IS
 * this screen), so this placeholder is hidden via md:flex.
 */
export default function HomePage() {
  return (
    <div className="hidden md:flex h-full flex-1 flex-col items-center justify-center gap-4 bg-bg-chat text-text-secondary">
      <MessageSquareDashed
        className="h-16 w-16 opacity-20"
        aria-hidden="true"
      />
      <div className="text-center">
        <p className="text-lg font-medium">Samvad</p>
        <p className="mt-1 text-sm opacity-70">
          Select a conversation to start messaging
        </p>
      </div>
    </div>
  );
}
