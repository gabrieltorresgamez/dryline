import type { Loop, Position } from "./api";
import { toSwissGrid } from "./swisstopo";

const ESCAPES: Record<string, string> = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" };
const xml = (text: string) => text.replace(/[&<>"]/g, (char) => ESCAPES[char]!);

/** Leaves out points that are less than a few metres off the line between their neighbours, because
 * older devices stop at 10,000 points (Douglas-Peucker, without recursion). */
export function thin(line: Position[], metres = 3): Position[] {
  const flat = line.map(toSwissGrid);
  const keep = new Set([0, line.length - 1]);
  const open: [number, number][] = [[0, line.length - 1]];
  for (let part = open.pop(); part; part = open.pop()) {
    const [first, last] = part;
    const [x, y] = flat[first]!;
    const dx = flat[last]![0] - x;
    const dy = flat[last]![1] - y;
    let farthest = 0;
    let most = metres;
    for (let i = first + 1; i < last; i++) {
      const px = flat[i]![0] - x;
      const py = flat[i]![1] - y;
      const along = Math.max(0, Math.min(1, (px * dx + py * dy) / (dx * dx + dy * dy || 1)));
      const off = Math.hypot(px - along * dx, py - along * dy);
      if (off > most) [farthest, most] = [i, off];
    }
    if (farthest) {
      keep.add(farthest);
      open.push([first, farthest], [farthest, last]);
    }
  }
  return line.filter((_, i) => keep.has(i));
}

/** A GPX 1.1 track with the whole ride, from the start and back (FR25, QR4). */
export function gpx(loop: Loop, start: string): string {
  const points = thin(loop.line).map(([lon, lat]) => `<trkpt lat="${lat}" lon="${lon}"/>`);
  return `<?xml version="1.0" encoding="UTF-8"?>
<gpx version="1.1" creator="Dryline" xmlns="http://www.topografix.com/GPX/1/1" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:schemaLocation="http://www.topografix.com/GPX/1/1 http://www.topografix.com/GPX/1/1/gpx.xsd">
<metadata>
<name>${xml(loop.name)}</name>
<desc>${xml(`From ${start} and back. Road signs and actual conditions come first. Roads: © OpenStreetMap contributors, ODbL, https://www.openstreetmap.org/copyright. Loop: Dryline contributors, CC BY-SA 4.0, https://creativecommons.org/licenses/by-sa/4.0/.`)}</desc>
</metadata>
<trk>
<name>${xml(loop.name)}</name>
<trkseg>
${points.join("\n")}
</trkseg>
</trk>
</gpx>
`;
}

export function fileName(loop: Loop, date: string): string {
  return `dryline-${loop.id}-${date}.gpx`;
}

/** Built here in the browser, so the server never sees that a ride is saved. */
export function save(name: string, content: string): void {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([content], { type: "application/gpx+xml" }));
  link.download = name;
  link.click();
  // Safari reads the file only after the click.
  setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
}
