import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The built bundle is served by Flask out of `web/dist`, so the base is "./"
// and the dev server proxies the API to the Python process on 8060.  That
// means `npm run dev` and the production bundle hit exactly the same routes.
export default defineConfig({
  plugins: [react()],
  base: "./",
  build: { outDir: "dist", emptyOutDir: true, chunkSizeWarningLimit: 900 },
  server: {
    port: 5173,
    proxy: { "/api": { target: "http://127.0.0.1:8060", changeOrigin: true } },
  },
});
