import type { Loop, Position, Roads } from "./api";
import { distance } from "./gpx";
import { toSwissGrid } from "./swisstopo";

const MOST_STOPS = 9; // Google Maps takes no more between the start and the end.
const CLOSE = 100; // Metres

/** Points of the line that keep Google Maps on it: first the passes, then what is farthest off. */
function stopsAlong({ line, passes }: Loop): Position[] {
  const flat = line.map(toSwissGrid);
  const chosen = [0, line.length - 1];
  const add = (candidates: number[], least: number) => {
    while (chosen.length < MOST_STOPS + 2) {
      let [farthest, most] = [0, least];
      for (const i of candidates) {
        if (chosen.includes(i)) continue;
        const next = chosen.findIndex((one) => one > i);
        const off = distance(flat[i]!, flat[chosen[next - 1]!]!, flat[chosen[next]!]!);
        if (off > most) [farthest, most] = [i, off];
      }
      if (!farthest) return;
      chosen.push(farthest);
      chosen.sort((a, b) => a - b);
    }
  };
  const crossed = passes.flatMap(({ lon, lat }) => {
    if (lon === undefined || lat === undefined) return [];
    const [x, y] = toSwissGrid([lon, lat]);
    const off = flat.map(([u, v]) => Math.hypot(u - x, v - y));
    return [off.indexOf(off.reduce((least, one) => Math.min(least, one)))];
  });
  add(crossed, -1);
  add([...line.keys()], CLOSE);
  return chosen.map((i) => line[i]!);
}

/** A link that opens the ride in Google Maps (FR50). Google learns it once the link is opened. */
export function toGoogleMaps(loop: Loop, roads: Roads): string {
  const stops = stopsAlong(loop).map(([lon, lat]) => `${lat.toFixed(5)},${lon.toFixed(5)}`);
  const avoid = [roads.motorways ? "" : "highways", roads.tolls ? "" : "tolls"].filter(Boolean);
  const url = new URL("https://www.google.com/maps/dir/?api=1&travelmode=driving");
  url.searchParams.set("origin", stops[0]!);
  url.searchParams.set("destination", stops.at(-1)!);
  if (stops.length > 2) url.searchParams.set("waypoints", stops.slice(1, -1).join("|"));
  if (avoid.length) url.searchParams.set("avoid", avoid.join(","));
  return url.href;
}
