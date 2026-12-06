import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Бэкенд для dev-прокси. По умолчанию — локальный server.py на 8000.
// Если порт занят, поднимите свой экземпляр и задайте KAFEDRA_API, напр.:
//   KAFEDRA_API=http://127.0.0.1:8010 npm run dev
const apiTarget = process.env.KAFEDRA_API || "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  base: "./",
  build: {
    outDir: "../deploy",
    emptyOutDir: true,
  },
  server: {
    proxy: {
      "/api": { target: apiTarget, changeOrigin: true },
    },
  },
});
