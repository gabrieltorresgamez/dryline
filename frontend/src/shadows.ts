import type { Position } from "./api";
import { toSwissGrid } from "./swisstopo";

/** One height every 200 m, from north to south, in the older Swiss grid LV03. */
export interface Grid {
  columns: number;
  rows: number;
  /** The outer edges, in metres. */
  west: number;
  north: number;
  cell: number;
  nodata: number;
  heights: Int16Array;
}

/** As `HeightReader.packed` writes it. */
export function readGrid(data: ArrayBuffer): Grid {
  const [columns, rows, west, south, cell, nodata] = new Int32Array(data, 0, 6) as unknown as [
    number,
    number,
    number,
    number,
    number,
    number,
  ];
  const heights = new Int16Array(data, 24, columns * rows);
  return { columns, rows, west, north: south + rows * cell, cell, nodata, heights };
}

const RADIANS = Math.PI / 180;

/** The direction, clockwise from north, and the height of the sun in degrees. The same as `sun_at`
 * on the server, so that the map and the chart agree. */
export function sunAt([lon, lat]: Position, time: Date): [direction: number, height: number] {
  const hour = time.getUTCHours() + time.getUTCMinutes() / 60;
  const day = (time.getTime() - Date.UTC(time.getUTCFullYear(), 0)) / 86_400_000;
  const year = ((2 * Math.PI) / 365) * (Math.floor(day) + (hour - 12) / 24);
  const { sin, cos } = Math;
  const minutes =
    229.18 *
    (0.000075 +
      0.001868 * cos(year) -
      0.032077 * sin(year) -
      0.014615 * cos(2 * year) -
      0.040849 * sin(2 * year));
  const tilt =
    0.006918 -
    0.399912 * cos(year) +
    0.070257 * sin(year) -
    0.006758 * cos(2 * year) +
    0.000907 * sin(2 * year) -
    0.002697 * cos(3 * year) +
    0.00148 * sin(3 * year);
  const turned = ((hour * 60 + minutes + 4 * lon) / 4 - 180) * RADIANS;
  const north = lat * RADIANS;
  const height = Math.asin(sin(north) * sin(tilt) + cos(north) * cos(tilt) * cos(turned));
  const direction = Math.atan2(sin(turned), cos(turned) * sin(north) - Math.tan(tilt) * cos(north));
  return [(direction / RADIANS + 180) % 360, height / RADIANS];
}

/** In `shade`, for places where a mountain could be missing in the heights (QR18). */
export const UNKNOWN = 255;
/** All of the place is in the shadow. 0: none of it. */
export const DARKEST = 200;
const MARGIN = 0.5; // Degrees, the same as on the server
const NEEDED = 10_300; // Metres towards the sun without a gap: 10 km on the server, and the cells around
const HIGHEST = 4810; // Metres, Mont Blanc. No mountain that is missing can be higher (QR18).
const SOFT = 20; // Metres of height from sun to shadow, so that the edges have no steps
const MISSING = -1e6;
const CORNERS = [
  [0, 0],
  [1, 0],
  [0, 1],
  [1, 1],
] as const;

/** The inverse of the approximation that swisstopo publishes, from the grid LV03. */
export function fromSwissGrid(east: number, north: number): Position {
  const y = (east - 600_000) / 1e6;
  const x = (north - 200_000) / 1e6;
  const lon = 2.6779094 + 4.728982 * y + 0.791484 * y * x + 0.1306 * y * x * x - 0.0436 * y ** 3;
  const lat =
    16.9023892 +
    3.238272 * x -
    0.270978 * y * y -
    0.002528 * x * x -
    0.0447 * y * y * x -
    0.014 * x ** 3;
  return [lon / 0.36, lat / 0.36];
}

/** For each place, how much of it lies in the shadow of a mountain, or null at night.
 *
 * Goes through the grid once, away from the sun, line by line. Each line remembers how high the
 * shadow of everything before it reaches, which is far quicker than looking from each place. */
export function shade(grid: Grid, time: Date): Uint8Array | null {
  const { columns, rows, west, north, cell, nodata, heights } = grid;
  // The sun stands a little differently in Geneva and in St. Moritz.
  const suns = CORNERS.map(([x, y]) => {
    const [east, up] = [west + x * columns * cell, north - y * rows * cell];
    const place = fromSwissGrid(east, up);
    const [direction, height] = sunAt(place, time);
    const turned = direction * RADIANS;
    const ahead = toSwissGrid([
      place[0] + (0.01 * Math.sin(turned)) / Math.cos(place[1] * RADIANS),
      place[1] + 0.01 * Math.cos(turned),
    ]);
    const [towards, upwards] = [ahead[0] - 2e6 - east, ahead[1] - 1e6 - up];
    return { towards, upwards, height, slope: Math.tan((height - MARGIN) * RADIANS) };
  });
  if (suns.every((sun) => sun.height <= 0)) return null;
  const mean = (values: number[]) => values.reduce((a, b) => a + b) / values.length;
  const towards = mean(suns.map((sun) => sun.towards));
  const upwards = mean(suns.map((sun) => sun.upwards));
  const goesDown = Math.abs(upwards) >= Math.abs(towards); // Row by row, or column by column
  const isForward = goesDown ? upwards > 0 : towards < 0;
  // How many cells to the side, and how far, one line closer to the sun is.
  const steps = suns.map((sun) => {
    const side = goesDown
      ? sun.towards / Math.abs(sun.upwards)
      : -sun.upwards / Math.abs(sun.towards);
    const metres = cell * Math.hypot(1, side);
    return { side, metres, drop: metres * sun.slope };
  });

  const [lines, places] = goesDown ? [rows, columns] : [columns, rows];
  const [line, next] = goesDown ? [columns, 1] : [1, columns];
  const result = new Uint8Array(columns * rows);
  let [before, now] = [new Float32Array(places).fill(MISSING), new Float32Array(places)];
  // How far it is to a gap, at least. A gap counts for its neighbours too, so it spreads sideways.
  let [clearBefore, clear] = [new Float32Array(places), new Float32Array(places)];
  for (let i = 0; i < lines; i++) {
    const at = isForward ? i : lines - 1 - i;
    const part = at / lines;
    const between = (key: "side" | "metres" | "drop", end: 0 | 1) => {
      const [a, b] = goesDown ? [end, end + 2] : [end * 2, end * 2 + 1];
      return steps[a]![key] * (1 - part) + steps[b]![key] * part;
    };
    const [side, metres, drop] = [between("side", 0), between("metres", 0), between("drop", 0)];
    const sideStep = (between("side", 1) - side) / places;
    const metresStep = (between("metres", 1) - metres) / places;
    const dropStep = (between("drop", 1) - drop) / places;
    /** Whether heights are missing right in the direction of the sun, up to so many metres away. */
    const hasGap = (n: number, needed: number) => {
      const [aside, far] = [side + n * sideStep, metres + n * metresStep];
      for (let k = 1; (k - 1) * far < needed; k++) {
        const closer = isForward ? at - k : at + k;
        const left = Math.floor(n + k * aside);
        if (closer < 0 || closer >= lines || left < 0 || left + 1 >= places) return true;
        const cellAt = closer * line + left * next;
        if (heights[cellAt] === nodata || heights[cellAt + next] === nodata) return true;
      }
      return false;
    };
    for (let n = 0; n < places; n++) {
      const from = n + side + n * sideStep;
      const left = Math.floor(from);
      let shadow = MISSING;
      let known = 0; // Up to the last cell before the gap, because the gap can begin right there
      if (left >= 0 && left + 1 < places) {
        const share = from - left;
        shadow = before[left]! * (1 - share) + before[left + 1]! * share - drop - n * dropStep;
        known = Math.min(clearBefore[left]!, clearBefore[left + 1]!);
      }
      const cellAt = at * line + n * next;
      const height = heights[cellAt]!;
      if (height === nodata) {
        result[cellAt] = UNKNOWN;
        now[n] = shadow;
        clear[n] = 0;
        continue;
      }
      now[n] = Math.max(height, shadow);
      clear[n] = known + metres + n * metresStep;
      const deep = (shadow - height) / SOFT + 0.5;
      result[cellAt] = Math.max(0, Math.min(deep, 1)) * DARKEST;
      if (deep >= 1 || known >= NEEDED) continue; // A gap can't make it sunny again.
      const slope = (drop + n * dropStep) / (metres + n * metresStep);
      const needed = slope > 0 ? Math.min(NEEDED, (HIGHEST - height) / slope) : NEEDED;
      if (known < needed && hasGap(n, needed)) result[cellAt] = UNKNOWN;
    }
    [before, now, clearBefore, clear] = [now, before, clear, clearBefore];
  }
  return result;
}

/** The part of the map that the picture covers. */
const [WEST, SOUTH, EAST, NORTH] = [5.9, 45.75, 10.55, 47.85] as const;
export const AREA: [Position, Position, Position, Position] = [
  [WEST, NORTH],
  [EAST, NORTH],
  [EAST, SOUTH],
  [WEST, SOUTH],
];
export const WIDTH = 1760; // About one point per cell
const mercator = (lat: number) => Math.asinh(Math.tan(lat * RADIANS)) / RADIANS;
export const HEIGHT = Math.round(((mercator(NORTH) - mercator(SOUTH)) / (EAST - WEST)) * WIDTH);

/** The cell of the grid under each point of the picture, or -1. It stays the same for every time. */
export function cellsBelow({ columns, rows, west, north, cell }: Grid): Int32Array {
  const cells = new Int32Array(WIDTH * HEIGHT);
  const [top, bottom] = [mercator(NORTH), mercator(SOUTH)];
  for (let y = 0, i = 0; y < HEIGHT; y++) {
    const up = top + ((y + 0.5) / HEIGHT) * (bottom - top);
    const lat = Math.atan(Math.sinh(up * RADIANS)) / RADIANS;
    for (let x = 0; x < WIDTH; x++, i++) {
      const lon = WEST + ((x + 0.5) / WIDTH) * (EAST - WEST);
      const [east, up] = toSwissGrid([lon, lat]);
      const column = Math.floor((east - 2e6 - west) / cell);
      const row = Math.floor((north - (up - 1e6)) / cell);
      const isInside = column >= 0 && column < columns && row >= 0 && row < rows;
      cells[i] = isInside ? row * columns + column : -1;
    }
  }
  return cells;
}

const INK = [32, 21, 21] as const; // As the outline of the route
const STRONGEST = 115; // Of 255, so that the map below stays readable
const HATCH = 6; // Points from line to line
const SUN = [255, 225, 180] as const; // On the dark map
const SUNNIEST = 56;
const LINE = [190, 190, 190] as const;
const BETWEEN = 45; // Zoomed in, no line may be in view, and it must not look sunny (QR18).

/** Dark where a mountain hides the sun, and hatched where nobody knows. On a dark map, a shadow can
 * hardly be seen, so the sun is painted instead. */
export function paint(
  shadows: Uint8Array,
  cells: Int32Array,
  isDark = false,
): Uint8ClampedArray<ArrayBuffer> {
  const picture = new Uint8ClampedArray(WIDTH * HEIGHT * 4);
  for (let i = 0; i < cells.length; i++) {
    const cell = cells[i]!;
    const shadow = cell < 0 ? UNKNOWN : shadows[cell]!;
    const isLine = ((i % WIDTH) + Math.floor(i / WIDTH)) % HATCH === 0;
    const isUnknown = shadow === UNKNOWN;
    let strength = isUnknown ? (isLine ? STRONGEST : BETWEEN) : (shadow / DARKEST) * STRONGEST;
    if (isDark) strength = isUnknown ? STRONGEST : (1 - shadow / DARKEST) * SUNNIEST;
    if (!strength) continue;
    picture.set(!isDark || (isUnknown && !isLine) ? INK : isUnknown ? LINE : SUN, i * 4);
    picture[i * 4 + 3] = strength;
  }
  return picture;
}
