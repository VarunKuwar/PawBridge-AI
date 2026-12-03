import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

const backendHttp = process.env.VITE_BACKEND_URL || "http://127.0.0.1:8000";
const backendWs = backendHttp.replace(/^http/, "ws");

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      "/api": backendHttp,
      "/health": backendHttp,
      "/ws": {
        target: backendWs,
        ws: true,
      },
    },
  },
});
