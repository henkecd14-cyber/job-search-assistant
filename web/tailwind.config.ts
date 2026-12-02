import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{js,ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        bg: "var(--bg)",
        surface: "var(--surface)",
        soft: "var(--surface-soft)",
        ink: "var(--ink)",
        muted: "var(--muted)",
        line: "var(--line)",
        accent: "var(--accent)",
        "accent-soft": "var(--accent-soft)",
        "fit-hi": "var(--fit-hi)",
        "fit-mid": "var(--fit-mid)",
        "fit-lo": "var(--fit-lo)",
        rose: "var(--rose)",
        "rose-soft": "var(--rose-soft)",
      },
      fontFamily: {
        sans: ["var(--font-sans)", "Inter", "system-ui", "sans-serif"],
        mono: ["var(--font-mono)", "JetBrains Mono", "ui-monospace", "monospace"],
      },
      boxShadow: {
        card: "0 1px 2px rgba(24,24,40,.04), 0 10px 28px rgba(24,24,40,.07)",
        soft: "0 1px 2px rgba(24,24,40,.05)",
      },
      borderRadius: {
        card: "20px",
        pill: "999px",
      },
    },
  },
  plugins: [],
};
export default config;
