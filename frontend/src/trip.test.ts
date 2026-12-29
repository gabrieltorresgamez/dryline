import { expect, test } from "vitest";
import type { Loop, Position } from "./api";
import { ahead, isBetter } from "./trip";

const at = (hour: number) => Date.UTC(2027, 6, 3, hour);
/** East on one road, a round trip to the north, and back on the same road. About 76 km each. */
const line: Position[] = [
  [8, 47],
  [9, 47],
  [9, 47.5],
  [8.9, 47.5],
  [8.9, 47],
  [8, 47],
];
const loop = {
  line,
  metres: 270_000,
  forecast: { departure: "2027-07-03T08:00:00Z", back: "2027-07-03T14:00:00Z" },
} as Loop;
const stop = (name: string, position: Position) => ({ name, position });
const stops = [
  stop("out", [8.5, 47]),
  stop("top", [9, 47.5]),
  stop("home", [8.4, 47]), // On the way back
];
const names = (here: Position, hour: number) =>
  ahead(loop, stops, here, at(hour)).map(({ name }) => name);

test("FR20: only the stops that are still ahead are left", () => {
  expect(names([8, 47], 8)).toEqual(["out", "top", "home"]);
  expect(names([9.001, 47.3], 10)).toEqual(["top", "home"]); // A little beside the road
  expect(names([9, 47.5], 11)).toEqual(["home"]); // Reached
  expect(names([8.9, 47.2], 12)).toEqual(["home"]);
});

test("FR20: on a road that is ridden twice, the time tells which one it is", () => {
  expect(names([8.2, 47], 8)).toEqual(["out", "top", "home"]);
  expect(names([8.7, 47], 9)).toEqual(["top", "home"]);
  expect(names([8.7, 47], 13)).toEqual(["home"]);
  expect(names([8.2, 47], 15)).toEqual([]);
});

test("FR20: less danger is better on the way, but more sun alone isn't", () => {
  const ranked = (...rank: number[]) => ({ forecast: { rank } }) as Loop;
  expect(isBetter(ranked(0, 0, 1, 0, -0.4, 0), ranked(0, 0, 1, 0, 0.7, 1))).toBe(false);
  expect(isBetter(ranked(0, 0, 0, 0, 2, 2), ranked(0, 0, 1, 0, -0.9, 0))).toBe(true);
});
