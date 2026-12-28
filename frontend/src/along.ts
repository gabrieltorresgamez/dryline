import type { Position } from "./api";
import { toSwissGrid } from "./swisstopo";

/** Turns a share of the way (0 to 1) into a place on the line, and back. The lengths of the line, of
 * the heights, and of the ride differ a little, so only the share means the same for all of them. */
export function follow(line: Position[]) {
  const flat = line.map(toSwissGrid);
  const ridden = [0];
  for (let i = 1; i < flat.length; i++) {
    const [a, b] = [flat[i - 1]!, flat[i]!];
    ridden.push(ridden[i - 1]! + Math.hypot(b[0] - a[0], b[1] - a[1]));
  }
  const length = ridden.at(-1)! || 1;
  let [west, south, east, north] = [Infinity, Infinity, -Infinity, -Infinity];
  for (const [lon, lat] of line) {
    [west, east] = [Math.min(west, lon), Math.max(east, lon)];
    [south, north] = [Math.min(south, lat), Math.max(north, lat)];
  }

  return {
    placeAt(share: number): Position {
      const at = share * length;
      const next = ridden.findIndex((far) => far >= at);
      if (next < 1) return line.at(next)!;
      const part = (at - ridden[next - 1]!) / (ridden[next]! - ridden[next - 1]!);
      const [a, b] = [line[next - 1]!, line[next]!];
      return [a[0] + part * (b[0] - a[0]), a[1] + part * (b[1] - a[1])];
    },

    /** Whether any of the line can be between these two corners. Much faster than `shareAt`. */
    canCross: ([left, bottom]: Position, [right, top]: Position) =>
      west <= right && east >= left && south <= top && north >= bottom,

    /** Where the line comes closest. */
    shareAt(place: Position): number {
      const [x, y] = toSwissGrid(place);
      let share = 0;
      let within = Infinity; // Squared, because Math.hypot is slow, and this runs with each mouse move.
      for (let i = 1; i < flat.length; i++) {
        const [a, b] = [flat[i - 1]!, flat[i]!];
        const [dx, dy] = [b[0] - a[0], b[1] - a[1]];
        const part = ((x - a[0]) * dx + (y - a[1]) * dy) / (dx * dx + dy * dy || 1);
        const on = Math.max(0, Math.min(1, part));
        const off = (a[0] + on * dx - x) ** 2 + (a[1] + on * dy - y) ** 2;
        if (off >= within) continue;
        within = Math.max(0, Math.sqrt(off) - 1) ** 2; // If a road is ridden twice, stay with the first.
        share = (ridden[i - 1]! + on * (ridden[i]! - ridden[i - 1]!)) / length;
      }
      return share;
    },
  };
}
