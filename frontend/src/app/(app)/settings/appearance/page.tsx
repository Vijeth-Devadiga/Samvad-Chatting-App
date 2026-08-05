"use client";

import { useUiStore, type Theme } from "@/stores/uiStore";

const THEMES: { value: Theme; label: string; description: string }[] = [
  {
    value: "system",
    label: "System",
    description: "Follows your device setting",
  },
  { value: "light", label: "Light", description: "Always light" },
  { value: "dark", label: "Dark", description: "Always dark" },
];

const FONT_SCALES = [
  { value: -2, label: "XS" },
  { value: -1, label: "S" },
  { value: 0, label: "M (default)" },
  { value: 2, label: "L" },
  { value: 4, label: "XL" },
  { value: 6, label: "XXL" },
];

export default function AppearanceSettingsPage() {
  const { theme, fontScale, setTheme, setFontScale } = useUiStore();

  return (
    <div className="max-w-xl space-y-8">
      <h2 className="text-xl font-semibold text-text-primary">Appearance</h2>

      {/* Theme */}
      <section aria-labelledby="theme-heading">
        <h3
          id="theme-heading"
          className="mb-4 text-base font-semibold text-text-primary"
        >
          Theme
        </h3>
        <div className="flex flex-col gap-2 rounded-panel bg-bg-panel p-4">
          {THEMES.map((t) => (
            <label
              key={t.value}
              className="flex cursor-pointer items-center gap-3 rounded-md p-2 hover:bg-bg-app"
            >
              <input
                type="radio"
                name="theme"
                value={t.value}
                checked={theme === t.value}
                onChange={() => setTheme(t.value)}
                className="accent-primary"
              />
              <div>
                <p className="text-sm font-medium text-text-primary">
                  {t.label}
                </p>
                <p className="text-xs text-text-secondary">{t.description}</p>
              </div>
            </label>
          ))}
        </div>
      </section>

      {/* Font scale */}
      <section aria-labelledby="font-heading">
        <h3
          id="font-heading"
          className="mb-2 text-base font-semibold text-text-primary"
        >
          Text size
        </h3>
        <p className="mb-4 text-xs text-text-secondary">
          Adjusts text size across the entire app.
        </p>
        <div className="rounded-panel bg-bg-panel p-4">
          <div className="flex items-center gap-2">
            <span className="text-xs text-text-secondary">A</span>
            <input
              type="range"
              min={-2}
              max={6}
              step={1}
              value={fontScale}
              onChange={(e) => setFontScale(Number(e.target.value))}
              aria-label="Text size"
              aria-valuetext={
                FONT_SCALES.find((f) => f.value === fontScale)?.label ?? ""
              }
              className="flex-1 accent-primary"
            />
            <span className="text-base text-text-secondary">A</span>
          </div>
          <div className="mt-2 flex justify-between text-xs text-text-secondary">
            {FONT_SCALES.map((s) => (
              <button
                key={s.value}
                type="button"
                onClick={() => setFontScale(s.value)}
                className={`rounded px-1 py-0.5 ${
                  fontScale === s.value ? "font-bold text-primary" : ""
                }`}
              >
                {s.label}
              </button>
            ))}
          </div>

          {/* Preview */}
          <div className="mt-4 rounded-bubble bg-bubble-sent p-3 text-text-primary">
            <p className="text-sm">This is how your messages will look.</p>
            <p className="mt-1 text-xs text-text-secondary">10:42</p>
          </div>
        </div>
      </section>
    </div>
  );
}
