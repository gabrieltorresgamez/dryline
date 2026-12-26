import { expect, test } from "vitest";
import { follow } from "./along";
import type { Position } from "./api";

const LINE: Position[] = [
  [8.5, 47],
  [8.5, 47.1],
  [8.5, 47.1], // Twice, which must not divide by zero.
  [8.5, 47.4],
];

test("FR24: a share of the way is a place on the ride, and the other way round", () => {
  const { placeAt, shareAt } = follow(LINE);
  expect(placeAt(0)).toEqual(LINE[0]);
  expect(placeAt(1)[1]).toBeCloseTo(47.4, 4);
  expect(placeAt(0.25)[1]).toBeCloseTo(47.1, 3);
  expect(placeAt(0.5)[1]).toBeCloseTo(47.2, 3);
  expect(shareAt([8.51, 47.2])).toBeCloseTo(0.5, 2); // Beside the road
  expect(shareAt([8.5, 46])).toBe(0);
  // On a road that is ridden there and back, the way there is meant, without jumps.
  const twice = follow([
    [8.5, 47],
    [8.5, 47.4],
    [8.5, 47],
  ]);
  for (const lat of [47.1, 47.2001, 47.30002])
    expect(twice.shareAt([8.501, lat])).toBeLessThan(0.5);
  expect(shareAt([8.5, 48])).toBeCloseTo(1, 6);
});
