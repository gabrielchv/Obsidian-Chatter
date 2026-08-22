import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    outDir: "../web",
    emptyOutDir: true,
    assetsDir: "assets",
  },
  server: {
    port: 5173,
    proxy: {
      "/chat": "http://localhost:8080",
      "/config": "http://localhost:8080",
      "/changes": "http://localhost:8080",
      "/undo": "http://localhost:8080",
      "/health": "http://localhost:8080",
      "/conversations": "http://localhost:8080",
      "/notes": "http://localhost:8080",
      "/gitlog": "http://localhost:8080",
    },
  },
});
