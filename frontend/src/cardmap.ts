import type { Position } from "./api";

// Plain colours, because MapLibre takes no others. A test compares them with the style sheets.
/** The chosen ride, the edge around it, and the other rides: `accent`, `canvas`, and `other`. */
export const RIDE = {
  light: { route: "#1545c2", halo: "#f5f6f2", other: "#6f7c85" },
  dark: { route: "#6ea2ff", halo: "#101519", other: "#9eabb5" },
  "hc-light": { route: "#0d2f8f", halo: "#ffffff", other: "#39434a" },
  "hc-dark": { route: "#9cc0ff", halo: "#090d10", other: "#a8b7c4" },
};
/** Of the signs on the map, which are the same in all themes: `ink` and `canvas` of the light one. */
export const INK = "#13181c";
export const PAPER = "#f5f6f2";

const EDGE = 16; // Pixels around the ride, for the dot at the start
const FINEST = 20; // Metres in one pixel, so that a very short ride still shows where it is
const RADIUS = 6_378_137; // Of the Web Mercator projection

const project = ([lon, lat]: Position): [number, number] => [
  (RADIUS * lon * Math.PI) / 180,
  RADIUS * Math.asinh(Math.tan((lat * Math.PI) / 180)),
];

/** The whole ride in a small still picture, and the address of the map behind it. */
export function cardMap(
  line: Position[],
  width: number,
  height: number,
  others: Position[][] = [],
  here: Position | null = null,
  numbers: Position[] = [],
) {
  const places = [line, ...others, here ? [here] : [], numbers].flat().map(project);
  let [west, south, east, north] = [Infinity, Infinity, -Infinity, -Infinity];
  for (const [x, y] of places) {
    west = Math.min(west, x);
    south = Math.min(south, y);
    east = Math.max(east, x);
    north = Math.max(north, y);
  }
  const scale = Math.max(
    (east - west) / (width - 2 * EDGE),
    (north - south) / (height - 2 * EDGE),
    FINEST,
  );
  const left = (west + east - width * scale) / 2;
  const top = (south + north + height * scale) / 2;
  const pointAt = (place: Position): [number, number] => {
    const [x, y] = project(place);
    return [(x - left) / scale, (top - y) / scale];
  };
  const draw = (line: Position[]) => {
    const points: [number, number][] = [];
    line.forEach((place, i) => {
      const point = pointAt(place);
      const last = points.at(-1);
      // Closer ones can't be seen, and rides have thousands.
      if (!last || i === line.length - 1 || Math.hypot(point[0] - last[0], point[1] - last[1]) > 1)
        points.push(point);
    });
    return points.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  };
  const box = [left, top - height * scale, left + width * scale, top].map(Math.round);
  const query = new URLSearchParams({
    SERVICE: "WMS",
    VERSION: "1.3.0",
    REQUEST: "GetMap",
    LAYERS: "ch.swisstopo.pixelkarte-grau",
    STYLES: "",
    CRS: "EPSG:3857",
    BBOX: box.join(","),
    WIDTH: String(width * 2), // Phones have at least two pixels for each.
    HEIGHT: String(height * 2),
    FORMAT: "image/jpeg",
  });
  return {
    start: pointAt(line[0]!),
    end: pointAt(line.at(-1)!),
    here: here && pointAt(here),
    numbers: numbers.map(pointAt),
    points: draw(line),
    others: others.map(draw),
    url: `https://wms.geo.admin.ch/?${query}`,
  };
}
