import type { Config } from "tailwindcss";

/**
 * All colors resolve to CSS custom properties (see src/app/globals.css) so that
 * light/dark theming (Frontend Spec §3.1, `[data-theme="dark"]`) requires no
 * class-name churn anywhere in the component tree.
 */
const config: Config = {
  darkMode: ["selector", '[data-theme="dark"]'],
  content: [
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        primary: {
          DEFAULT: "var(--color-primary)",
          hover: "var(--color-primary-hover)",
        },
        accent: "var(--color-accent)",
        "bg-app": "var(--color-bg-app)",
        "bg-panel": "var(--color-bg-panel)",
        "bg-chat": "var(--color-bg-chat)",
        "bubble-sent": "var(--color-bubble-sent)",
        "bubble-received": "var(--color-bubble-received)",
        "text-primary": "var(--color-text-primary)",
        "text-secondary": "var(--color-text-secondary)",
        "text-on-primary": "var(--color-text-on-primary)",
        success: "var(--color-success)",
        danger: "var(--color-danger)",
        warning: "var(--color-warning)",
        "tick-read": "var(--color-tick-read)",
        border: "var(--color-border)",
      },
      borderRadius: {
        bubble: "var(--radius-bubble)",
        panel: "var(--radius-panel)",
        modal: "var(--radius-modal)",
      },
      fontFamily: {
        sans: ["var(--font-inter)", "system-ui", "sans-serif"],
      },
      fontSize: {
        xs: "calc(12px + var(--font-scale, 0px))",
        sm: "calc(14px + var(--font-scale, 0px))",
        base: "calc(16px + var(--font-scale, 0px))",
        lg: "calc(18px + var(--font-scale, 0px))",
        xl: "calc(22px + var(--font-scale, 0px))",
      },
      keyframes: {
        "fade-in": { from: { opacity: "0" }, to: { opacity: "1" } },
        "slide-up": {
          from: { transform: "translateY(8px)", opacity: "0" },
          to: { transform: "translateY(0)", opacity: "1" },
        },
      },
      animation: {
        "fade-in": "fade-in 150ms ease-out",
        "slide-up": "slide-up 200ms ease-out",
      },
    },
  },
  plugins: [],
};
export default config;
