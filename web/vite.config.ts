import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: {
      "/api": "http://127.0.0.1:8765",
      "/ws": {
        target: "ws://127.0.0.1:8765",
        ws: true,
      },
      "/files": "http://127.0.0.1:8765",
      "/simulations": "http://127.0.0.1:8765",
      "/engine": "http://127.0.0.1:8765",
      "/lessons": "http://127.0.0.1:8765",
    },
  },
  build: {
    outDir: "dist",
    emptyOutDir: true,
    rollupOptions: {
      output: {
        manualChunks: {
          "react-vendor": ["react", "react-dom"],
          katex: ["katex"],
          icons: ["lucide-react"],
          recharts: ["recharts"],
          motion: ["framer-motion"],
          markdown: ["react-markdown", "rehype-katex", "remark-gfm", "remark-math"],
        },
      },
    },
  },
});
