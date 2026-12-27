import { fireEvent, render } from "@testing-library/svelte";
import { expect, test, vi } from "vitest";
import type { Position } from "./api";
import CardMap from "./CardMap.svelte";
import { cardMap } from "./cardmap";

const box = (url: string) => new URL(url).searchParams.get("BBOX")!.split(",").map(Number);
const places = (points: string) => points.split(" ").map((one) => one.split(",").map(Number));

test.each<[string, Position[]]>([
  [
    "long",
    [
      [6.1, 46.2],
      [9.8, 46.3],
      [6.1, 46.2],
    ],
  ],
  [
    "narrow",
    [
      [8.5, 46.0],
      [8.52, 47.6],
      [8.5, 46.0],
    ],
  ],
  [
    "tiny",
    [
      [8.5, 47.0],
      [8.501, 47.0],
      [8.5, 47.0],
    ],
  ],
])("FR2: a %s ride is in the picture as a whole, in the right shape", (_, line) => {
  const { points, start, url } = cardMap(line, 320, 140);
  for (const [x, y] of places(points)) {
    expect(x).toBeGreaterThanOrEqual(15);
    expect(x).toBeLessThanOrEqual(305);
    expect(y).toBeGreaterThanOrEqual(15);
    expect(y).toBeLessThanOrEqual(125);
  }
  const [west, south, east, north] = box(url) as [number, number, number, number];
  expect((east - west) / (north - south)).toBeCloseTo(320 / 140, 2);
  // The start is where the map behind it has it.
  const x = (line[0]![0] * 20_037_508.34) / 180;
  expect(west + (start[0] * (east - west)) / 320).toBeCloseTo(x, -2);
});

test("FR2: north is up, and heights are those of the map", () => {
  // Bern, in the projection of the map: 828,117 east and 5,933,754 north
  const { start, url } = cardMap(
    [
      [7.4391, 46.949],
      [7.5, 47.4],
      [7.6, 47.3],
    ],
    320,
    140,
  );
  const [, south, , north] = box(url) as [number, number, number, number];
  expect(Math.abs(north - (start[1] * (north - south)) / 140 - 5_933_754)).toBeLessThan(100);
  expect(start[1]).toBeGreaterThan(100);
});

test("QR6: thousands of points become few", () => {
  const line = Array.from({ length: 6000 }, (_, i): Position => [8 + i / 6000, 47]);
  expect(places(cardMap(line, 320, 140).points).length).toBeLessThan(300);
});

test("FR2: a new ride asks for its picture, also after the one before failed", async () => {
  vi.spyOn(Element.prototype, "clientWidth", "get").mockReturnValue(320);
  window.IntersectionObserver = class {
    constructor(seen: IntersectionObserverCallback) {
      queueMicrotask(() => seen([{ isIntersecting: true } as never], this as never));
    }
    observe() {}
    disconnect() {}
  } as never;
  window.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as never;
  const ride = (east: number): Position[] => [
    [8.5, 47.0],
    [east, 47.2],
    [8.5, 47.0],
  ];
  const { container, rerender } = render(CardMap, { line: ride(8.7) });
  const picture = () => container.querySelector("img");
  await vi.waitFor(() => expect(picture()).toBeTruthy());
  const first = picture()!;

  await rerender({ line: ride(8.9) });
  await fireEvent.error(first); // The answer for the old ride comes late.
  expect(picture()).toBeTruthy();
  expect(picture()!.src).not.toBe(first.src);

  await fireEvent.error(picture()!);
  expect(picture()).toBeNull();
  await rerender({ line: ride(9.1) });
  expect(picture()).toBeTruthy();
});
