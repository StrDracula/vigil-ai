/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        obsidian: {
          950: "#070B12",
          900: "#0A0F18",
          850: "#0D131F",
          800: "#0F1623",
          750: "#131C2B",
          700: "#1B2538",
          600: "#243149",
        },
        cyanGlow: {
          400: "#22D3EE",
          500: "#06B6D4",
          600: "#1CA3B8",
          950: "#0D1F2D",
        },
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "monospace"],
      },
    },
  },
  plugins: [],
};
