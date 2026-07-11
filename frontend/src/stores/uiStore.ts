import { create } from "zustand";

export type ActiveModal = "newChat" | "newGroup" | "mediaViewer" | null;
export type Theme = "light" | "dark" | "system";
export type ConnectionState =
  | "connecting"
  | "connected"
  | "reconnecting"
  | "disconnected"
  | "failed";

interface UIState {
  activeModal: ActiveModal;
  mediaViewerIndex: number;
  theme: Theme;
  fontScale: number; // px delta applied via --font-scale
  connectionState: ConnectionState;
  setActiveModal: (modal: ActiveModal) => void;
  setMediaViewerIndex: (index: number) => void;
  setTheme: (theme: Theme) => void;
  setFontScale: (scale: number) => void;
  setConnectionState: (state: ConnectionState) => void;
}

export const useUiStore = create<UIState>((set) => ({
  activeModal: null,
  mediaViewerIndex: 0,
  theme: "system",
  fontScale: 0,
  connectionState: "connecting",
  setActiveModal: (modal) => set({ activeModal: modal }),
  setMediaViewerIndex: (index) => set({ mediaViewerIndex: index }),
  setTheme: (theme) => set({ theme }),
  setFontScale: (scale) => set({ fontScale: scale }),
  setConnectionState: (state) => set({ connectionState: state }),
}));
