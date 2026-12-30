import { ApiError, isClosed, type Loop, type Position } from "./api";
import { longDate } from "./format";
import { toSwissGrid } from "./swisstopo";

const ESCAPES: Record<string, string> = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" };
const xml = (text: string) => text.replace(/[&<>"]/g, (char) => ESCAPES[char]!);

/** How far a place is from the straight line between two others, on the Swiss grid. */
export function distance([x, y]: Position, [ax, ay]: Position, [bx, by]: Position): number {
  const [px, py, dx, dy] = [x - ax, y - ay, bx - ax, by - ay];
  const along = Math.max(0, Math.min(1, (px * dx + py * dy) / (dx * dx + dy * dy || 1)));
  return Math.hypot(px - along * dx, py - along * dy);
}

/** Leaves out points that are less than a few metres off the line between their neighbours, because
 * older devices stop at 10,000 points (Douglas-Peucker, without recursion). */
export function thin(line: Position[], metres = 3): Position[] {
  const flat = line.map(toSwissGrid);
  const keep = new Set([0, line.length - 1]);
  const open: [number, number][] = [[0, line.length - 1]];
  for (let part = open.pop(); part; part = open.pop()) {
    const [first, last] = part;
    let farthest = 0;
    let most = metres;
    for (let i = first + 1; i < last; i++) {
      const off = distance(flat[i]!, flat[first]!, flat[last]!);
      if (off > most) [farthest, most] = [i, off];
    }
    if (farthest) {
      keep.add(farthest);
      open.push([first, farthest], [farthest, last]);
    }
  }
  return line.filter((_, i) => keep.has(i));
}

/** A GPX 1.1 track with the whole ride, for example "From Zürich and back" (FR25, QR4). */
export function gpx(loop: Loop, way: string, isFromLoop: boolean): string {
  const credit = isFromLoop
    ? " Loop: Dryline contributors, CC BY-SA 4.0, https://creativecommons.org/licenses/by-sa/4.0/."
    : "";
  // Devices show the name, and often not the description.
  const name = isClosed(loop) ? `Closed: ${loop.name}` : loop.name;
  const closed = loop.passes
    .filter(({ status }) => status === "closed")
    .map(({ name, date, source }) => `${name}, as of ${longDate(date!)} (${source})`);
  if (loop.closed_road)
    closed.push(
      `a road on the way, as of ${longDate(loop.closed_road.updated)} (Federal Roads Office)`,
    );
  const banned = loop.passes.flatMap(({ name, ban }) =>
    ban ? `${name}, ${ban.when}, as of ${longDate(ban.date)} (${ban.source})` : [],
  );
  const warning = [
    closed.length ? ` Closed when this file was saved: ${closed.join("; ")}.` : "",
    banned.length ? ` Closed to motorcycles: ${banned.join("; ")}.` : "",
  ].join("");
  const points = thin(loop.line).map(([lon, lat]) => `<trkpt lat="${lat}" lon="${lon}"/>`);
  return `<?xml version="1.0" encoding="UTF-8"?>
<gpx version="1.1" creator="Dryline" xmlns="http://www.topografix.com/GPX/1/1" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:schemaLocation="http://www.topografix.com/GPX/1/1 http://www.topografix.com/GPX/1/1/gpx.xsd">
<metadata>
<name>${xml(name)}</name>
<desc>${xml(`${way}.${warning} Road signs and actual conditions come first. Roads: © OpenStreetMap contributors, ODbL, https://www.openstreetmap.org/copyright.${credit}`)}</desc>
</metadata>
<trk>
<name>${xml(name)}</name>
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
export function save(name: string, content: string, type = "application/gpx+xml"): void {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([content], { type }));
  link.download = name;
  link.click();
  // Safari reads the file only after the click.
  setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
}

const MAX_FILE = 10_000_000; // Bytes. A day at one point per second has about 5 MB.

export interface Imported {
  name: string;
  points: Position[];
  /** Planned stops, which are far apart. A track has points along the whole way instead. */
  isRoute: boolean;
  /** How many more tracks or routes the file has. */
  more: number;
}

/** Reads the first track of a GPX file, or its first route (FR25, QR14). */
export async function readGpx(file: File): Promise<Imported> {
  if (file.size > MAX_FILE) throw new ApiError("This file is too large. The limit is 10 MB.");
  const text = await file.text();
  // Nothing in GPX needs it, and it can blow up or point to other files.
  if (/<!(DOCTYPE|ENTITY)/i.test(text)) throw new ApiError("This isn't a plain GPX file.");
  const parsed = new DOMParser().parseFromString(text, "application/xml");
  if (parsed.querySelector("parsererror") || parsed.documentElement.localName !== "gpx") {
    throw new ApiError("This isn't a GPX file, or it is damaged.");
  }
  for (const [kind, point] of [
    ["trk", "trkpt"],
    ["rte", "rtept"],
  ] as const) {
    const all = [...parsed.getElementsByTagNameNS("*", kind)]
      .map((one) => ({ one, points: positions(one.getElementsByTagNameNS("*", point)) }))
      .filter(({ points }) => points.length > 1);
    if (!all.length) continue;
    const { one, points } = all[0]!;
    const name = [...one.children].find((child) => child.localName === "name")?.textContent.trim();
    return {
      // The pass can be open again. If not, the ride says so itself.
      name: name?.replace(/^(Closed: )+/, "").slice(0, 80) || "Ride from your file",
      points,
      isRoute: kind === "rte",
      more: all.length - 1,
    };
  }
  throw new ApiError("This file has no track and no route, so there is nothing to ride.");
}

function positions(points: HTMLCollectionOf<Element>): Position[] {
  return [...points].map((point) => {
    const position = ["lon", "lat"].map((name) => parseFloat(point.getAttribute(name) ?? ""));
    if (!position.every((value) => Math.abs(value) <= 180) || Math.abs(position[1]!) > 90) {
      throw new ApiError("This GPX file is damaged: a place in it has no valid position.");
    }
    return position as Position;
  });
}
