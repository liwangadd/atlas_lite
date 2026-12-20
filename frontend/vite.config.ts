import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const proxyTarget = process.env.VITE_PROXY_TARGET || "http://127.0.0.1:8080";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": { target: proxyTarget, changeOrigin: true },
      "/docs": { target: proxyTarget, changeOrigin: true },
      "/redoc": { target: proxyTarget, changeOrigin: true },
      "/openapi.json": { target: proxyTarget, changeOrigin: true },
    },
  },
});
