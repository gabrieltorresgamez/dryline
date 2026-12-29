import type { Loop, Position, Suggestions } from "./api";
import { toSwissGrid } from "./swisstopo";
import { warnings } from "./warnings";

const SAME_ROAD = 200; // Metres. A ride can use one road twice.
const REACHED = 300;

/** How far along the line, for every place where it comes closest. */
function along(line: Position[], place: Position, from = 0): { closest: number; at: number[] } {
  const [x, y] = toSwissGrid(place);
  const found: { off: number; at: number }[] = [];
  let ridden = 0;
  let a = toSwissGrid(line[0]!);
  for (const point of line.slice(1)) {
    const b = toSwissGrid(point);
    const [dx, dy] = [b[0] - a[0], b[1] - a[1]];
    const length = Math.hypot(dx, dy);
    const part = length
      ? Math.min(1, Math.max(0, ((x - a[0]) * dx + (y - a[1]) * dy) / length ** 2))
      : 0;
    const at = ridden + part * length;
    if (at >= from) found.push({ off: Math.hypot(a[0] + part * dx - x, a[1] + part * dy - y), at });
    ridden += length;
    a = b;
  }
  const closest = found.reduce((least, { off }) => Math.min(least, off), Infinity);
  return {
    closest,
    at: found.filter(({ off }) => off <= closest + SAME_ROAD).map(({ at }) => at),
  };
}

/** The stops that the rider hasn't reached yet. Where a road is ridden twice, the time decides. */
export function ahead<Stop extends { position: Position }>(
  { line, metres, forecast }: Loop,
  stops: Stop[],
  here: Position,
  now: number,
): Stop[] {
  const leave = Date.parse(forecast.departure);
  const share = (now - leave) / (Date.parse(forecast.back) - leave);
  const planned = metres * Math.min(1, Math.max(0, share));
  const off = (at: number) => Math.abs(at - planned);
  const ridden = along(line, here).at.reduce((a, b) => (off(b) < off(a) ? b : a), Infinity);
  let before = 0;
  return stops.filter(({ position }) => {
    before = along(line, position, before).at[0] ?? before;
    return before > ridden + REACHED;
  });
}

/** Whether to look for something better: too much rain, a danger, or a closed road. */
export const isTrouble = (loop: Loop) =>
  ["over", "unknown"].includes(loop.forecast.outlook) || warnings(loop).length > 0;

export const isBetter = ({ forecast: a }: Loop, { forecast: b }: Loop) => {
  const i = a.rank.findIndex((value, i) => value !== b.rank[i]);
  // More sun or less of the same road, the last two values, are no reason to change the way.
  return i >= 0 && i < a.rank.length - 2 && a.rank[i]! < b.rank[i]!;
};

/** The rest of the ride, leaving now, and leaving later if that has better weather. */
export function rest(now: Suggestions, later: Suggestions | null): Suggestions {
  const [first] = now.loops;
  const [second] = later?.loops ?? [];
  const loops = [{ ...first!, id: "rest", name: "Your ride from here" }];
  if (second && isBetter(second, first!)) {
    loops.unshift({ ...second, id: "rest-later", name: "Your ride, leaving later" });
  }
  return { ...now, loops, available: loops.length };
}

export function whereAmI(): Promise<Position> {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) return reject(new Error("no location"));
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => resolve([coords.longitude, coords.latitude]),
      reject,
      { timeout: 10_000, maximumAge: 60_000 },
    );
  });
}
