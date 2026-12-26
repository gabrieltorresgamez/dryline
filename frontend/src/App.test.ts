import { render, screen } from "@testing-library/svelte";
import { expect, test } from "vitest";
import App from "./App.svelte";

test("shows the wordmark and a heading", () => {
  render(App);
  expect(screen.getByRole("link", { name: "Dryline" }).textContent).toBe("DRYLINE.");
  expect(screen.getByRole("heading", { level: 1 })).toBeTruthy();
});
