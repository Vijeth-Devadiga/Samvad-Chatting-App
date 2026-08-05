import { create } from "zustand";

export interface TypingUser {
  userId: string;
  userName: string;
}

interface PresenceState {
  onlineUsers: Set<string>;
  lastSeenByUser: Record<string, string | null>;
  typingByConversation: Record<string, TypingUser[]>;
  setOnline: (userId: string, isOnline: boolean) => void;
  setLastSeen: (userId: string, lastSeen: string | null) => void;
  setTyping: (
    conversationId: string,
    userId: string,
    userName: string,
    isTyping: boolean,
  ) => void;
  clearTypingForConversation: (conversationId: string) => void;
}

/** Server-side TTL for typing indicators (REQ-PRES-013). The client mirrors this
 *  as a defensive auto-clear in case the explicit `typing_stop` event is lost. */
export const TYPING_TTL_MS = 5000;

export const usePresenceStore = create<PresenceState>((set) => ({
  onlineUsers: new Set(),
  lastSeenByUser: {},
  typingByConversation: {},

  setOnline: (userId, isOnline) =>
    set((state) => {
      const next = new Set(state.onlineUsers);
      if (isOnline) next.add(userId);
      else next.delete(userId);
      return { onlineUsers: next };
    }),

  setLastSeen: (userId, lastSeen) =>
    set((state) => ({
      lastSeenByUser: { ...state.lastSeenByUser, [userId]: lastSeen },
    })),

  setTyping: (conversationId, userId, userName, isTyping) =>
    set((state) => {
      const current = state.typingByConversation[conversationId] ?? [];
      const withoutUser = current.filter((u) => u.userId !== userId);
      const next = isTyping
        ? [...withoutUser, { userId, userName }]
        : withoutUser;
      return {
        typingByConversation: {
          ...state.typingByConversation,
          [conversationId]: next,
        },
      };
    }),

  clearTypingForConversation: (conversationId) =>
    set((state) => ({
      typingByConversation: {
        ...state.typingByConversation,
        [conversationId]: [],
      },
    })),
}));
