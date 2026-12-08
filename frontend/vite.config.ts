import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// `make dev` runs the API on :8000; the dev server proxies API calls there.
const backend = "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/api": backend, "/health": backend },
  },
  build: { outDir: "dist", sourcemap: false },
});
