import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig(({ command }) => ({
  // The built dashboard is served from /dashboard/ on the static host. A
  // relative base ("./") breaks there: the host answers /dashboard without
  // redirecting to /dashboard/, so "./assets/..." resolves against the site
  // root and 404s. An absolute base works at both /dashboard and /dashboard/.
  // The dev server still serves from the root, where it is simpler to reach.
  base: command === "build" ? process.env.VITE_BASE ?? "/dashboard/" : "/",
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
}));
