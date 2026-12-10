import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  base: process.env.VITE_BASE || "/",
  server: {
    port: 5173,
    proxy: {
      "/api": "http://127.0.0.1:3010",
      "/health": "http://127.0.0.1:3010",
    },
  },
});
