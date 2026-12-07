import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  // Relative asset paths, so a built dashboard can be opened straight from
  // disk or served from any sub-path. Hosting it under a sub-path on a server
  // that does not redirect to a trailing slash needs an absolute base instead:
  // set VITE_BASE=/that-path/ at build time.
  base: process.env.VITE_BASE ?? "./",
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
  // `npm run preview` serves the production build; it needs the same proxy so
  // a built dashboard can be demonstrated without the dev server.
  preview: {
    port: 4173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
});
