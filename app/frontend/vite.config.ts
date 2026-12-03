import { defineConfig } from "vite";
export default defineConfig({
  base: process.env.WORKBENCH_BASE || "/",
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
});
