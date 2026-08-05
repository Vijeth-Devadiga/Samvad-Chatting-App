import { create } from "zustand";
import type { components } from "@/types/api.gen";

type UserProfile = components["schemas"]["UserProfile"];

interface AuthState {
  accessToken: string | null;
  user: UserProfile | null;
  /** Distinguishes "we haven't checked yet" from "checked, logged out" so the
   *  route guard doesn't flash a redirect before bootstrap finishes. */
  status: "idle" | "loading" | "authenticated" | "unauthenticated";
  setSession: (token: string, user: UserProfile) => void;
  updateUser: (patch: Partial<UserProfile>) => void;
  clearSession: () => void;
  setStatus: (status: AuthState["status"]) => void;
}

/**
 * IMPORTANT: `accessToken` SHALL never be written to localStorage, sessionStorage,
 * or any other persistent/serializable store — only this in-memory Zustand slice.
 * On full page load the token is gone by design; `AuthBootstrap` re-hydrates it
 * via the BFF refresh route, which relies on the HttpOnly refresh cookie instead.
 */
export const useAuthStore = create<AuthState>((set) => ({
  accessToken: null,
  user: null,
  status: "idle",
  setSession: (token, user) =>
    set({ accessToken: token, user, status: "authenticated" }),
  updateUser: (patch) =>
    set((state) => ({
      user: state.user ? { ...state.user, ...patch } : state.user,
    })),
  clearSession: () =>
    set({ accessToken: null, user: null, status: "unauthenticated" }),
  setStatus: (status) => set({ status }),
}));
