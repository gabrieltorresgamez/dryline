import { createHash } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import { svelte } from "@sveltejs/vite-plugin-svelte";
import { svelteTesting } from "@testing-library/svelte/vite";
import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";

/** The service worker needs the names of all files, which only the build knows (FR46). */
function serviceWorker(): Plugin {
  let files: string[] = [];
  return {
    name: "service-worker",
    apply: "build",
    enforce: "post", // Vite takes empty files out again before that.
    generateBundle(_, bundle) {
      files = [
        "/favicon.svg",
        "/theme.js",
        ...Object.keys(bundle)
          .filter((name) => !/\.html$|-italic-|mono-latin-ext/.test(name)) // The app has no italics, and only numbers in mono.
          .map((name) => `/${name}`),
      ].sort();
      const code = readFileSync(new URL("src/sw.js", import.meta.url), "utf8");
      const page = bundle["index.html"];
      const others = ["theme.js", "favicon.svg"].map((name) =>
        readFileSync(new URL(`public/${name}`, import.meta.url), "utf8"),
      );
      if (page?.type !== "asset") this.error("the page is missing");
      const version = createHash("sha256")
        .update([code, page.source, ...others, ...files].join())
        .digest("hex");
      const values = `const FILES = ${JSON.stringify(files)};\nconst VERSION = "${version.slice(0, 12)}";\n`;
      this.emitFile({ type: "asset", fileName: "sw.js", source: values + code });
    },
    writeBundle({ dir }) {
      // One missing file, and browsers don't install the service worker at all.
      const missing = files.filter((name) => !existsSync(dir + name));
      if (missing.length) this.error(`the service worker lists missing files: ${missing.join()}`);
    },
  };
}

export default defineConfig({
  plugins: [svelte(), svelteTesting(), serviceWorker()],
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
  build: { rolldownOptions: { input: ["index.html", "privacy.html", "sources.html"] } },
  // As the app counts days. On a machine in UTC, it is still yesterday after midnight.
  test: {
    environment: "jsdom",
    env: { TZ: "Europe/Zurich" },
    setupFiles: "src/setup-tests.ts",
  },
});
