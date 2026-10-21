import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        // 专业金融终端暗色主题
        terminal: {
          bg: "#0a0e14",
          panel: "#11161f",
          panelHover: "#161d28",
          border: "#1e2633",
          text: "#e6edf3",
          muted: "#8b98a5",
          accent: "#4ea1ff",
          accentHover: "#3b8ee6",
          positive: "#39d98a",
          negative: "#ff6b6b",
          warning: "#f5b544",
        },
      },
      fontSize: {
        xxs: ["10px", "14px"],
      },
    },
  },
  plugins: [],
};

export default config;
