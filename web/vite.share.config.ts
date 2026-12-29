import { defineConfig } from "vite";

// The script of a page to send (src/share): one file without anything beside it, which Open Maker puts into that page (open_maker/share).
export default defineConfig({
  build: {
    outDir: "../open_maker/share",
    emptyOutDir: false,
    copyPublicDir: false,
    modulePreload: false,
    chunkSizeWarningLimit: 1400,
    rolldownOptions: { input: "src/share/main.ts", output: { entryFileNames: "viewer.js", format: "iife" } },
  },
});
