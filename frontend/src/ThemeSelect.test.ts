import { fireEvent, render, screen } from "@testing-library/svelte";
import { readFileSync } from "node:fs";
import { beforeEach, expect, test, vi } from "vitest";
import ThemeSelect from "./ThemeSelect.svelte";

const script = readFileSync("public/theme.js", "utf8");
const system = { dark: false, contrast: false };

function start() {
  window.matchMedia = vi.fn((query: string) => ({
    matches: query.includes("contrast") ? system.contrast : system.dark,
    addEventListener: vi.fn(),
  })) as unknown as typeof window.matchMedia;
  new Function(script)();
  return render(ThemeSelect);
}

const theme = () => document.documentElement.dataset.theme;

beforeEach(() => {
  localStorage.clear();
  system.dark = system.contrast = false;
});

test.each([
  [false, false, "light"],
  [true, false, "dark"],
  [false, true, "hc-light"],
  [true, true, "hc-dark"],
])("qr6 auto follows the system: dark %s, more contrast %s", (dark, contrast, expected) => {
  Object.assign(system, { dark, contrast });
  start();
  expect(theme()).toBe(expected);
});

test("qr6 a choice applies at once and is kept", async () => {
  const { unmount } = start();
  await fireEvent.change(screen.getByLabelText("Theme"), { target: { value: "hc" } });
  expect(theme()).toBe("hc-light");
  unmount();
  start();
  expect((screen.getByLabelText("Theme") as HTMLSelectElement).value).toBe("hc");
  expect(theme()).toBe("hc-light");
});

test("qr6 a theme chosen in another tab updates the page and the select", async () => {
  start();
  localStorage.setItem("theme", "dark");
  await fireEvent(window, new StorageEvent("storage", { key: "theme", newValue: "dark" }));
  expect(theme()).toBe("dark");
  expect((screen.getByLabelText("Theme") as HTMLSelectElement).value).toBe("dark");
});

test("qr6 standalone pages show and wire their plain theme select", () => {
  document.body.innerHTML =
    '<div hidden><select aria-label="Theme" data-theme-select><option value="auto">Auto</option><option value="dark">Dark</option></select></div>';
  window.matchMedia = vi.fn(() => ({
    matches: false,
    addEventListener: vi.fn(),
  })) as unknown as typeof window.matchMedia;
  new Function(script)();
  const select = document.querySelector("select[data-theme-select]") as HTMLSelectElement;
  expect(select.closest("[hidden]")).toBeNull();
  select.value = "dark";
  select.dispatchEvent(new Event("change"));
  expect(theme()).toBe("dark");
  expect(localStorage.getItem("theme")).toBe("dark");
  document.body.innerHTML = "";
});
