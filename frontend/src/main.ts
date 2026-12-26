import { mount } from "svelte";
import App from "./App.svelte";
import "./torres/tokens.css";
import "./dryline.css";

mount(App, { target: document.getElementById("app")! });
