"use client";

import { useEffect } from "react";
import { useUiStore } from "@/stores/uiStore";

const THEME_KEY = "samvad:theme";
const FONT_SCALE_KEY = "samvad:font_scale";

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const { theme, fontScale, setTheme, setFontScale } = useUiStore();

  // Hydrate from localStorage on mount
  useEffect(() => {
    const storedTheme = localStorage.getItem(THEME_KEY);
    if (
      storedTheme === "light" ||
      storedTheme === "dark" ||
      storedTheme === "system"
    ) {
      setTheme(storedTheme);
    }
    const storedScale = localStorage.getItem(FONT_SCALE_KEY);
    if (storedScale !== null) {
      const parsed = Number(storedScale);
      if (!isNaN(parsed)) setFontScale(parsed);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Apply theme to document root
  useEffect(() => {
    const root = document.documentElement;
    if (theme === "dark") {
      root.setAttribute("data-theme", "dark");
    } else if (theme === "light") {
      root.removeAttribute("data-theme");
    } else {
      // system: follow prefers-color-scheme
      const mq = window.matchMedia("(prefers-color-scheme: dark)");
      const apply = (dark: boolean) => {
        if (dark) root.setAttribute("data-theme", "dark");
        else root.removeAttribute("data-theme");
      };
      apply(mq.matches);
      mq.addEventListener("change", (e) => apply(e.matches));
      return () => mq.removeEventListener("change", (e) => apply(e.matches));
    }
  }, [theme]);

  // Apply font scale CSS variable
  useEffect(() => {
    document.documentElement.style.setProperty(
      "--font-scale",
      `${fontScale}px`,
    );
    localStorage.setItem(FONT_SCALE_KEY, String(fontScale));
  }, [fontScale]);

  return <>{children}</>;
}
