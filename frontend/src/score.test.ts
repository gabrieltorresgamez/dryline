// @vitest-environment jsdom
import { render } from "@testing-library/svelte";
import { expect, test, vi } from "vitest";
import ForecastScore from "./ForecastScore.svelte";

vi.mock("./forecast-score.json", () => ({ default: null }));

test("FR60: without a result, the card isn't shown", () => {
  expect(render(ForecastScore).container.textContent).toBe("");
});
