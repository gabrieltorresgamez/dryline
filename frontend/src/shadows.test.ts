import { expect, test } from "vitest";
import {
  AREA,
  cellsBelow,
  DARKEST,
  fromSwissGrid,
  type Grid,
  HEIGHT,
  paint,
  readGrid,
  shade,
  sunAt,
  UNKNOWN,
  WIDTH,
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

test("FR53: a mountain throws its shadow in the right direction from every side", () => {
  const peak = grid((row, column) => Math.hypot(row - MIDDLE, column - MIDDLE) < 8);
  for (const time of [
    "06-21T05:30",
    "06-21T08:30",
    "06-21T14:00",
    "06-21T17:10",
    "12-21T09:30",
    "12-21T13:30",
  ]) {
    const when = new Date(`2027-${time}:00Z`);
    const [direction, height] = sunAt([8.3, 47], when);
    const reach = 8 + 1000 / Math.tan((height * Math.PI) / 180) / 200;
    const shadows = shade(peak, when);
    const beside = (turned: number, far: number) => {
      const angle = ((direction + turned) * Math.PI) / 180;
      return at(
        shadows,
        Math.round(MIDDLE - far * Math.cos(angle)),
        Math.round(MIDDLE + far * Math.sin(angle)),
      );
    };
    expect(beside(180, 8 + (reach - 8) * 0.5), time).toBe(DARKEST);
    expect(beside(180, reach + 4), time).toBe(0);
    for (const turned of [0, 90, 270]) expect(beside(turned, 11), time).toBe(0);
  }
});

test("FR53: the sun is down only when it is down everywhere", () => {
  const all: Grid = { ...grid(() => false), west: 480_000, north: 302_000, cell: 1800 };
  // In the east it is up already, in the west not yet.
  expect(sunAt([10.5, 46.6], new Date("2027-06-21T03:36:00Z"))[1]).toBeGreaterThan(0);
  expect(sunAt([6, 46.2], new Date("2027-06-21T03:36:00Z"))[1]).toBeLessThan(0);
  expect(shade(all, new Date("2027-06-21T03:36:00Z"))).not.toBeNull();
});

test("FR53, QR18: the picture lies on the right place, and outside the heights it is unknown", () => {
  const one = grid(() => false);
  const cells = cellsBelow(one);
  /** The point of the picture at a place, as the map stretches it between the corners. */
  const point = ([lon, lat]: readonly [number, number]) => {
    const [[west, north], , [east, south]] = AREA;
    const up = (degrees: number) => Math.log(Math.tan(Math.PI / 4 + (degrees * Math.PI) / 360));
    const x = Math.floor(((lon - west) / (east - west)) * WIDTH);
    return x + WIDTH * Math.floor(((up(north) - up(lat)) / (up(north) - up(south))) * HEIGHT);
  };
  for (const [row, column] of [
    [20, 30],
    [150, 40],
    [60, 170],
  ] as const) {
    const place = fromSwissGrid(646_100 + column * 200, 230_900 - row * 200);
    const cell = cells[point(place)]!;
    expect(Math.abs(Math.floor(cell / SIZE) - row)).toBeLessThanOrEqual(1);
    expect(Math.abs((cell % SIZE) - column)).toBeLessThanOrEqual(1);
  }
  const outside = point([6.15, 46.2]); // Geneva
  expect(cells[outside]).toBe(-1);
  expect(paint(new Uint8Array(SIZE * SIZE), cells)[outside * 4 + 3]).toBeGreaterThan(30);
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

test("FR53: a gap beside the direction of the sun changes nothing", () => {
  const flat = grid(() => false);
  const gap = (isGap: (row: number, column: number) => boolean) => ({
    ...flat,
    heights: flat.heights.map((height, i) =>
      isGap(Math.floor(i / SIZE), i % SIZE) ? NODATA : height,
    ),
  });
  const noon = new Date("2027-12-21T11:25:00Z"); // In the south
  const besides = gap((row, column) => row > MIDDLE + 10 && column > MIDDLE + 5);
  expect(at(shade(besides, noon), MIDDLE, MIDDLE)).toBe(0);
  expect(at(shade(besides, noon), MIDDLE, MIDDLE + 15)).toBe(UNKNOWN);
  const evening = new Date("2027-06-21T17:10:00Z"); // In the west, and a little north
  const south = gap((row, column) => row > MIDDLE + 5 && column < MIDDLE - 10);
  expect(at(shade(south, evening), MIDDLE, MIDDLE)).toBe(0);
  expect(at(shade(south, evening), MIDDLE + 30, MIDDLE)).toBe(UNKNOWN);
});

test("FR53, QR18: near a gap, it is unknown only if a mountain there could hide the sun", () => {
  const isWall = (row: number) => row === MIDDLE - 2;
  for (const [time, row, expected] of [
    // At noon in June, the highest mountain reaches about 2 km.
    ["06-21T11:28", MIDDLE - 5, UNKNOWN],
    ["06-21T11:28", MIDDLE - 15, 0],
    // In December, the sun is too low to know.
    ["12-21T11:25", MIDDLE - 15, UNKNOWN],
    ["12-21T11:25", MIDDLE - 45, UNKNOWN],
    ["12-21T11:25", MIDDLE - 60, 0],
  ] as const) {
    const flat = grid(() => false);
    flat.heights.fill(NODATA, MIDDLE * SIZE, (MIDDLE + 1) * SIZE);
    expect(at(shade(flat, new Date(`2027-${time}:00Z`)), row, MIDDLE), `${time} ${row}`).toBe(
      expected,
    );
  }
  // A mountain in front of the gap hides the sun, whatever stands in the gap.
  const wall = grid(isWall);
  wall.heights.fill(NODATA, MIDDLE * SIZE, (MIDDLE + 1) * SIZE);
  const noon = shade(wall, new Date("2027-12-21T11:25:00Z"));
  expect(at(noon, MIDDLE - 6, MIDDLE)).toBe(DARKEST);
  expect(at(noon, MIDDLE - 40, MIDDLE)).toBe(UNKNOWN);
});

test("FR53, QR18: a gap counts from every direction, and the edge of the heights is one", () => {
  for (const time of ["06-21T04:10", "12-21T09:00", "12-21T14:00", "06-21T15:30", "06-21T18:50"]) {
    const when = new Date(`2027-${time}:00Z`);
    const [direction, height] = sunAt([8.3, 47], when);
    expect(height, time).toBeGreaterThan(1);
    const beside = (turned: number) => {
      const angle = ((direction + turned) * Math.PI) / 180; // The gap is 3 km away and 1 km wide.
      const [up, right] = [MIDDLE - 15 * Math.cos(angle), MIDDLE + 15 * Math.sin(angle)];
      const flat = grid(() => false);
      for (let i = 0; i < SIZE * SIZE; i++)
        if (Math.hypot(Math.floor(i / SIZE) - up, (i % SIZE) - right) < 2.5)
          flat.heights[i] = NODATA;
      return at(shade(flat, when), MIDDLE, MIDDLE);
    };
    expect(beside(0), time).toBe(UNKNOWN);
    for (const turned of [25, 180, -25]) expect(beside(turned), time).toBe(0);
  }
  // The sun has just risen, lower than the margin.
  const early = new Date("2027-06-21T03:39:00Z");
  expect(sunAt([8.3, 47], early)[1]).toBeLessThan(0.5);
  expect(
    at(
      shade(
        grid(() => false),
        early,
      ),
      MIDDLE,
      SIZE - 1,
    ),
  ).toBe(UNKNOWN);
});

test("FR53, QR18: a gap counts to the last cell, and also if the direction only touches it", () => {
  const missing = (row: number, column: number) => {
    const flat = grid(() => false);
    flat.heights[row * SIZE + column] = NODATA;
    return flat;
  };
  const noon = new Date("2027-06-21T11:28:00Z"); // In the south
  const [, height] = sunAt([8.3, 47], noon);
  const reach = (4810 - 500) / Math.tan(((height - 0.5) * Math.PI) / 180) / 200; // In cells
  const last = Math.ceil(reach); // It can begin right behind the cell before it.
  expect(at(shade(missing(MIDDLE + last, MIDDLE), noon), MIDDLE, MIDDLE)).toBe(UNKNOWN);
  expect(at(shade(missing(MIDDLE + last + 1, MIDDLE), noon), MIDDLE, MIDDLE)).toBe(0);
  const morning = new Date("2027-12-21T09:30:00Z"); // In the south east
  const [direction] = sunAt([8.3, 47], morning);
  const aside = -Math.tan((direction * Math.PI) / 180);
  const down = [10, 11, 12, 13].find((k) => Math.abs(((k * aside) % 1) - 0.5) < 0.2)!;
  const left = MIDDLE + Math.floor(down * aside);
  for (const [column, expected] of [
    [left - 1, 0],
    [left, UNKNOWN],
    [left + 1, UNKNOWN],
    [left + 2, 0],
  ] as const)
    expect(at(shade(missing(MIDDLE + down, column), morning), MIDDLE, MIDDLE)).toBe(expected);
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
  const [line, ...between] = strength(UNKNOWN).sort((a, b) => b - a);
  expect(line).toBeGreaterThan(80); // One line in six points
  expect(new Set(between).size).toBe(1);
  expect(between[0]).toBeGreaterThan(30); // Zoomed in, only this may be in view.
  expect(between[0]).toBeLessThan(line! / 2);
});

test("FR53: the heights are read as the server packs them", () => {
  const data = new ArrayBuffer(24 + 8);
  new Int32Array(data, 0, 6).set([2, 2, 480_000, 62_000, 200, NODATA]);
  new Int16Array(data, 24).set([1, 2, 3, NODATA]);
  const { north, heights, columns } = readGrid(data);
  expect([north, columns, ...heights]).toEqual([62_400, 2, 1, 2, 3, NODATA]);
});
