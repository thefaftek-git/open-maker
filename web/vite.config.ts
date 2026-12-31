import react from "@vitejs/plugin-react";
import { loadEnv, type Plugin } from "vite";
import { defineConfig } from "vitest/config";

const HOST = "http://127.0.0.1:8765";

/** A changed version that somebody else offers has a name and a logo of its own (TRADEMARKS.md, `src/lib/hosted.ts`). `VITE_CALLED="The Workshop" npm run build -- …`, see `friends/`. */
const called = loadEnv("", ".", "VITE_").VITE_CALLED ?? "";
if (called && !/^[A-Za-z0-9][A-Za-z0-9 ]{0,30}$/.test(called)) throw new Error("VITE_CALLED may have letters, digits and spaces in it.");
const CUBE = "%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'%3E%3Cpath d='M8 1 14 4.5 8 8 2 4.5Z' fill='%238fc1b5'/%3E%3Cpath d='M2 4.5 8 8V15L2 11.5Z' fill='%23437d73'/%3E%3Cpath d='M14 4.5 8 8V15L14 11.5Z' fill='%23265a52'/%3E%3C/svg%3E";
const ownName = (): Plugin => ({
  name: "own-name",
  enforce: "pre",
  transform: (code, id) => (called && /\/web\/src\/.*\.tsx?$/.test(id) && code.includes("Open Maker") ? { code: code.replaceAll("Open Maker", called), map: null } : undefined),
  transformIndexHtml: (html) =>
    !called ? html : html.replaceAll("Open Maker", called).replace(/(<link rel="icon" href="data:image\/svg\+xml,)[^"]*/, `$1${CUBE}`).replace(/<svg viewBox="0 0 32 32"[\s\S]*?<\/svg>/, ""),
});

export default defineConfig({
  plugins: [ownName(), react()],
  // For work on the page: start Open Maker, then `npm run dev`. Open Maker only answers requests that come from itself.
  // Some tests read our list of plugins, which lies beside the page.
  server: { port: 5173, strictPort: true, fs: { allow: [".", "../open_maker/marketplace"] }, proxy: { "/api": { target: HOST, changeOrigin: true, headers: { origin: HOST, "sec-fetch-site": "same-origin" } } } },
  // What a script or a stylesheet of ours loads lies beside it, whatever address the page stands below (src/lib/below.ts).
  experimental: { renderBuiltUrl: (_, { hostType }) => (hostType === "html" ? undefined : { relative: true }) },
  build: {
    outDir: called ? "../friends/page" : "../open_maker/page",
    emptyOutDir: true,
    chunkSizeWarningLimit: 1400,
    rolldownOptions: { output: { manualChunks: (id: string) => (/node_modules\/(three|@react-three|three-stdlib)/.test(id) ? "three" : undefined) } },
  },
  test: { environment: "jsdom", globals: true, setupFiles: ["src/test/setup.ts"], include: ["src/**/*.test.{ts,tsx}"], css: { include: [/sizes\.css/, /\?raw/] } }, // some tests read our stylesheets
});
