import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/lib/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        slate: {
          50: "rgb(var(--fs-slate-50) / <alpha-value>)",
          100: "rgb(var(--fs-slate-100) / <alpha-value>)",
          200: "rgb(var(--fs-slate-200) / <alpha-value>)",
          300: "rgb(var(--fs-slate-300) / <alpha-value>)",
          400: "rgb(var(--fs-slate-400) / <alpha-value>)",
          500: "rgb(var(--fs-slate-500) / <alpha-value>)",
          600: "rgb(var(--fs-slate-600) / <alpha-value>)",
          700: "rgb(var(--fs-slate-700) / <alpha-value>)",
          800: "rgb(var(--fs-slate-800) / <alpha-value>)",
          900: "rgb(var(--fs-slate-900) / <alpha-value>)",
          950: "rgb(var(--fs-slate-950) / <alpha-value>)",
        },
      },
      fontFamily: {
        sans: ["Inter", "-apple-system", "BlinkMacSystemFont", "PingFang SC", "sans-serif"],
        mono: ["JetBrains Mono", "SFMono-Regular", "Menlo", "monospace"],
      },
    },
  },
  plugins: [],
};

export default config;
