import { expect, test } from "vitest";
import { DEFAULT_ROADS, type Loop, type PassStatus, type Position } from "./api";
import { toGoogleMaps } from "./google";

const pass = (lon?: number, lat?: number): PassStatus => ({
  name: "P",
  status: "open",
  source: null,
  date: null,
  expires: null,
  lon,
  lat,
});
const link = (line: Position[], passes: PassStatus[] = [], roads = DEFAULT_ROADS) =>
  new URL(toGoogleMaps({ line, passes } as unknown as Loop, roads)).searchParams;
const stops = (query: URLSearchParams) => query.get("waypoints")?.split("|") ?? [];

/** From west to east, with bends of about 7 km to the north and south. */
const WAVES = Array.from({ length: 401 }, (_, i): Position => [
  7 + i / 200,
  47 + Math.sin(i / 8) / 15,
]);

test("FR50: the link has the start, the end, and the roads that the rider avoids", () => {
  const line: Position[] = [
    [8.54, 47.38],
    [8.85, 46.87],
    [8.6, 47.3],
  ];
  expect(Object.fromEntries(link(line))).toEqual({
    api: "1",
    travelmode: "driving",
    origin: "47.38000,8.54000",
    destination: "47.30000,8.60000",
    waypoints: "46.87000,8.85000",
    avoid: "highways",
  });
  const all = { ...DEFAULT_ROADS, motorways: true, tolls: false };
  expect(link(line, [], all).get("avoid")).toBe("tolls");
});

test("FR50: a round trip keeps its way, and a straight one needs no places between", () => {
  const there: Position[] = [
    [8.5, 47],
    [8.6, 47],
    [8.7, 47],
  ];
  expect(stops(link([...there, there[1]!, there[0]!]))).toEqual(["47.00000,8.70000"]);
  expect(link(there).has("waypoints")).toBe(false);
});

test("FR50: Google takes nine places, so the passes come first, in riding order", () => {
  expect(stops(link(WAVES))).toHaveLength(9);
  // On a straight part, where nothing else would choose them.
  const [a, b] = [WAVES[100]!, WAVES[301]!];
  const chosen = stops(link(WAVES, [pass(b[0], b[1]), pass(a[0], a[1])]));
  const text = ([lon, lat]: Position) => `${lat.toFixed(5)},${lon.toFixed(5)}`;
  expect(chosen).toHaveLength(9);
  expect(chosen).toContain(text(a));
  expect(chosen).toContain(text(b));
  const east = chosen.map((one) => Number(one.split(",")[1]));
  expect(east).toEqual(east.toSorted((x, y) => x - y));
  expect(
    stops(
      link(
        WAVES,
        WAVES.slice(1, 60).map(([lon, lat]) => pass(lon, lat)),
      ),
    ),
  ).toHaveLength(9);
});

test("FR50: a ride saved before passes had a place can still be opened", () => {
  expect(stops(link(WAVES, [pass()]))).toHaveLength(9);
});
