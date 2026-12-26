import { mount } from "svelte";
import App from "./App.svelte";
import "./torres/tokens.css";
import "./dryline.css";

mount(App, { target: document.getElementById("app")! });

performance.setResourceTimingBufferSize(2000); // To know which parts of the map were loaded.
// Without HTTPS, browsers don't allow it, and the app needs a network.
if (import.meta.env.PROD) void navigator.serviceWorker?.register("/sw.js").catch(() => {});
