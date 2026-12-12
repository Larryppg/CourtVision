import { resolve } from "node:path";
import { defineConfig } from "vite";

export default defineConfig({
  root: resolve(import.meta.dirname),
  build: { target: "esnext" },
  server: {
    port: Number(process.env.WEB_PORT ?? 5173),
    proxy: {
      "/api/v1/": {
        target: `http://127.0.0.1:${process.env.PORT ?? "8000"}`,
        ws: true,
      },
    },
  },
});
