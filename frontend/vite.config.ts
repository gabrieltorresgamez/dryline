import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { svelte } from "@sveltejs/vite-plugin-svelte";
import { svelteTesting } from "@testing-library/svelte/vite";
import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";

/** The service worker needs the names of all files, which only the build knows (FR46). */
function serviceWorker(): Plugin {
  return {
    name: "service-worker",
    apply: "build",
    generateBundle(_, bundle) {
      const files = [
        "/favicon.svg",
        "/theme.js",
        ...Object.keys(bundle)
          .filter((name) => !name.endsWith(".html"))
          .map((name) => `/${name}`),
      ].sort();
      const code = readFileSync(new URL("src/sw.js", import.meta.url), "utf8");
      const theme = readFileSync(new URL("public/theme.js", import.meta.url), "utf8");
      const version = createHash("sha256")
        .update(code + theme + files.join())
        .digest("hex");
      const values = `const FILES = ${JSON.stringify(files)};\nconst VERSION = "${version.slice(0, 12)}";\n`;
      this.emitFile({ type: "asset", fileName: "sw.js", source: values + code });
    },
  };
}

export default defineConfig({
  plugins: [svelte(), svelteTesting(), serviceWorker()],
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
  build: { rolldownOptions: { input: ["index.html", "privacy.html"] } },
  test: { environment: "jsdom" },
});
