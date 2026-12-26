import type { Loop } from "./api";

const ESCAPES: Record<string, string> = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" };
const xml = (text: string) => text.replace(/[&<>"]/g, (char) => ESCAPES[char]!);

/** A GPX 1.1 track with the whole ride, from the start and back (FR25, QR4). */
export function gpx(loop: Loop, start: string): string {
  const points = loop.line.map(([lon, lat]) => `<trkpt lat="${lat}" lon="${lon}"/>`);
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
