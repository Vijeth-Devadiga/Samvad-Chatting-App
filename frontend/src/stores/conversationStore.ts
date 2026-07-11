import { create } from "zustand";

interface ConversationState {
  /** Local pin-order override, applied on top of server `is_pinned`/`updated_at`. */
  pinnedOrder: string[];
  /** conversationId -> draft text. Persisted to localStorage (non-sensitive). */
  draftMessages: Record<string, string>;
  setDraft: (conversationId: string, text: string) => void;
  clearDraft: (conversationId: string) => void;
}

const DRAFTS_KEY = "samvad:drafts";

function loadDrafts(): Record<string, string> {
  if (typeof window === "undefined") return {};
  try {
    const raw = window.localStorage.getItem(DRAFTS_KEY);
    return raw ? (JSON.parse(raw) as Record<string, string>) : {};
  } catch {
    return {};
  }
}

function persistDrafts(drafts: Record<string, string>) {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(DRAFTS_KEY, JSON.stringify(drafts));
  } catch {
    // Storage full or disabled (private browsing) — drafts are a convenience, not critical.
  }
}

export const useConversationStore = create<ConversationState>((set, get) => ({
  pinnedOrder: [],
  draftMessages: loadDrafts(),
  setDraft: (conversationId, text) => {
    const next = { ...get().draftMessages };
    if (text.trim()) next[conversationId] = text;
    else delete next[conversationId];
    persistDrafts(next);
    set({ draftMessages: next });
  },
  clearDraft: (conversationId) => {
    const next = { ...get().draftMessages };
    delete next[conversationId];
    persistDrafts(next);
    set({ draftMessages: next });
  },
}));
