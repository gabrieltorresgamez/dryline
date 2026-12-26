import { expect, test } from "vitest";
import {
  cellsBelow,
  DARKEST,
  fromSwissGrid,
  type Grid,
  paint,
  readGrid,
  shade,
  sunAt,
  UNKNOWN,
} from "./shadows";
import { toSwissGrid } from "./swisstopo";

const NODATA = -32768;
const SIZE = 201;
const MIDDLE = 100;

/** 40 km around Luzern, 500 m high, with one wall from north to south or west to east. */
function grid(isHigh: (row: number, column: number) => boolean, height = 1500): Grid {
  const heights = new Int16Array(SIZE * SIZE).map((_, i) =>
    isHigh(Math.floor(i / SIZE), i % SIZE) ? height : 500,
  );
  return {
    columns: SIZE,
    rows: SIZE,
    west: 646_000,
    north: 231_000,
    cell: 200,
    nodata: NODATA,
    heights,
  };
}
const at = (shadows: Uint8Array | null, row: number, column: number) =>
  shadows![row * SIZE + column];

test("FR53: the sun stands where the server says it does", () => {
  // From sun_at in core/sun.py
  const [direction, height] = sunAt([8.54, 47.38], new Date("2027-06-21T11:28:00Z"));
  expect(direction).toBeCloseTo(180, 0);
  expect(height).toBeCloseTo(66.06, 0);
  expect(sunAt([8.54, 47.38], new Date("2027-12-21T23:00:00Z"))[1]).toBeLessThan(-60);
});

test("FR53: the Swiss grid goes both ways", () => {
  for (const place of [
    [6.1, 46.2],
    [8.54, 47.38],
    [10.4, 46.6],
  ] as const) {
    const [east, north] = toSwissGrid([...place]);
    const [lon, lat] = fromSwissGrid(east - 2e6, north - 1e6);
    expect(lon).toBeCloseTo(place[0], 4);
    expect(lat).toBeCloseTo(place[1], 4);
  }
});

test("FR53: a wall throws its shadow away from the sun, as far as the sun is low", () => {
  const wall = grid((_, column) => column === MIDDLE);
  // In the evening, the sun stands in the west, 20 degrees high: 1000 m reach about 2.8 km.
  const evening = new Date("2027-06-21T17:10:00Z");
  const [direction, height] = sunAt([8.3, 47], evening);
  expect(direction).toBeGreaterThan(260);
  const reach = 1000 / Math.tan(((height - 0.5) * Math.PI) / 180) / 200;
  const shadows = shade(wall, evening);
  expect(at(shadows, MIDDLE, MIDDLE + Math.floor(reach) - 2)).toBe(DARKEST);
  expect(at(shadows, MIDDLE, MIDDLE + Math.ceil(reach) + 2)).toBe(0);
  expect(at(shadows, MIDDLE, MIDDLE - 2)).toBe(0); // On the side of the sun
  const morning = shade(wall, new Date("2027-06-21T06:00:00Z"));
  expect(at(morning, MIDDLE, MIDDLE - 5)).toBe(DARKEST);
  expect(at(morning, MIDDLE, MIDDLE + 2)).toBe(0);
  // At noon in winter, the shadow falls to the north.
  const noon = shade(
    grid((row) => row === MIDDLE),
    new Date("2027-12-21T11:25:00Z"),
  );
  expect(at(noon, MIDDLE - 5, MIDDLE)).toBe(DARKEST);
  expect(at(noon, MIDDLE + 2, MIDDLE)).toBe(0);
});

test("FR53, QR18: where heights are missing within 10 km towards the sun, nobody knows", () => {
  const flat = grid(() => false);
  for (let row = 0; row < SIZE; row++) flat.heights[row * SIZE + MIDDLE] = NODATA;
  const shadows = shade(flat, new Date("2027-06-21T17:10:00Z")); // The sun is in the west.
  expect(at(shadows, MIDDLE, MIDDLE)).toBe(UNKNOWN);
  expect(at(shadows, MIDDLE, MIDDLE + 40)).toBe(UNKNOWN);
  expect(at(shadows, MIDDLE, MIDDLE + 60)).toBe(0);
  expect(at(shadows, MIDDLE, MIDDLE - 5)).toBe(0);
  expect(at(shadows, MIDDLE, 5)).toBe(UNKNOWN); // The edge of the heights
});

test("FR53: at night there is no picture", () => {
  expect(
    shade(
      grid(() => false),
      new Date("2027-06-21T23:00:00Z"),
    ),
  ).toBeNull();
});

test("FR53, QR18: the picture is dark in the shadow, clear in the sun, and hatched where it is unknown", () => {
  const one = grid(() => false);
  const cells = cellsBelow(one);
  const strength = (value: number) => {
    const picture = paint(new Uint8Array(SIZE * SIZE).fill(value), cells);
    const inside = [...cells.keys()].filter((i) => cells[i] === MIDDLE * SIZE + MIDDLE);
    const from = inside[0]!;
    return Array.from({ length: 6 }, (_, i) => picture[(from + i) * 4 + 3]!);
  };
  expect(new Set(strength(0))).toEqual(new Set([0]));
  expect(Math.min(...strength(DARKEST))).toBeGreaterThan(80);
  expect(strength(UNKNOWN).filter(Boolean)).toHaveLength(1); // One line in six points
});

test("FR53: the heights are read as the server packs them", () => {
  const data = new ArrayBuffer(24 + 8);
  new Int32Array(data, 0, 6).set([2, 2, 480_000, 62_000, 200, NODATA]);
  new Int16Array(data, 24).set([1, 2, 3, NODATA]);
  const { north, heights, columns } = readGrid(data);
  expect([north, columns, ...heights]).toEqual([62_400, 2, 1, 2, 3, NODATA]);
});
