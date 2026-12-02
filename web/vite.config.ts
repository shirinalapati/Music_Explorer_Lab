/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Relative base so the same build works on GitHub Pages (/Music_Explorer_Lab/) and from a laptop.
export default defineConfig({
  base: "./",
  define: {
    __BUILD_SHA__: JSON.stringify(process.env.GIT_SHA || "local"),
  },
  plugins: [react()],
  build: {
    target: "es2022",
    chunkSizeWarningLimit: 4000,
  },
  test: {
    include: ["tests/unit/**/*.test.ts"],
    environment: "node",
  },
});
