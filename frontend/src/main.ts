import { mount } from "svelte";
import App from "./App.svelte";
import "./torres/foundation.css";
import "./torres/tokens.css";
import "./dryline.css";

// Before the first numbers show, or they would change their width.
for (const weight of [400, 500, 600]) void document.fonts.load(`${weight} 1em "IBM Plex Mono"`);

mount(App, { target: document.getElementById("app")! });

performance.setResourceTimingBufferSize(2000); // To know which parts of the map were loaded.
// Without HTTPS, browsers don't allow it, and the app needs a network.
if (import.meta.env.PROD) void navigator.serviceWorker?.register("/sw.js").catch(() => {});
