/// <reference types="vitest/config" />
import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

// The dashboard never talks to the engine directly: /api is proxied to the Twinie API.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "TWINIE_");
  const target = env.TWINIE_API_URL || "http://127.0.0.1:8000";
  return {
    plugins: [react()],
    server: { host: "127.0.0.1", port: 5173, proxy: { "/api": target } },
    preview: { host: "127.0.0.1", port: 4173, proxy: { "/api": target } },
    test: { environment: "jsdom", include: ["src/**/*.test.{ts,tsx}"] },
  };
});
