import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const backend = process.env.PIS_BACKEND_URL || "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/auth": backend,
      "/consent": backend,
      "/exchange": backend,
      "/audit": backend,
      "/demo": backend,
      "/seed": backend,
      "/health": backend,
    },
  },
});
