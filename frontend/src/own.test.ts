import { afterEach, expect, test, vi } from "vitest";
import { DEFAULT_ROADS, type Position, type Waypoint } from "./api";
import { readGpx } from "./gpx";
import { fromFile, insert, type Own } from "./own";

const file = (content: string) => new File([content], "ride.gpx");
const point = (kind: string, [lon, lat]: Position) => `<${kind} lat="${lat}" lon="${lon}"/>`;
const A: Position = [8.5, 47.3];
const B: Position = [8.6, 47.2];
const C: Position = [8.8, 47.1];
const track = (points: Position[], name = "") =>
  `<trk>${name && `<name>${name}</name>`}<trkseg>${points.map((one) => point("trkpt", one)).join("")}</trkseg></trk>`;
const gpx = (content: string) =>
  `<?xml version="1.0"?><gpx version="1.1" xmlns="http://www.topografix.com/GPX/1/1">${content}</gpx>`;

afterEach(() => vi.unstubAllGlobals());

function follow(stops: Position[], missed = 0) {
  const asked: { points: Position[] }[] = [];
  vi.stubGlobal("fetch", async (_: string, options: RequestInit) => {
    asked.push(JSON.parse(String(options.body)));
    return Response.json({ stops, missed_metres: missed });
  });
  return asked;
}

test("FR25: reads the first track, also in several parts and without a namespace", async () => {
  const parts = track([A, B]).replace("</trk>", `<trkseg>${point("trkpt", C)}</trkseg></trk>`);
  const read = await readGpx(file(gpx(track([A]) + parts + track([B, C], "Second"))));
  expect(read).toEqual({
    name: "Ride from your file",
    points: [A, B, C],
    isRoute: false,
    more: 1,
  });
  const old = await readGpx(file(`<gpx>${track([A, B], "Old &amp; &lt;b&gt;")}</gpx>`));
  expect(old.name).toBe("Old & <b>");
});

test("QR14: refuses files that are too large, broken, empty, or point elsewhere", async () => {
  const large = file("x");
  Object.defineProperty(large, "size", { value: 10_000_001 });
  await expect(readGpx(large)).rejects.toThrow(/too large/);
  const outside = `<!DOCTYPE gpx [<!ENTITY x SYSTEM "file:///etc/passwd">]><gpx>&x;</gpx>`;
  await expect(readGpx(file(outside))).rejects.toThrow(/plain GPX/);
  await expect(readGpx(file("hello"))).rejects.toThrow(/isn't a GPX file/);
  await expect(readGpx(file("<html/>"))).rejects.toThrow(/isn't a GPX file/);
  await expect(readGpx(file(gpx("")))).rejects.toThrow(/no track and no route/);
  for (const wrong of [
    ["x", 47],
    [8, 95],
    [200, 47],
  ] as unknown as Position[]) {
    await expect(readGpx(file(gpx(track([A, wrong]))))).rejects.toThrow(/damaged/);
  }
});

test("FR25: a file starts where it starts, and ends elsewhere if it does", async () => {
  follow([A, B, C]);
  const read = { name: "Home to C", points: [A, B, C], isRoute: false, more: 0 };
  const { own, start } = await fromFile(read, null, DEFAULT_ROADS);
  expect(start.position).toEqual(A);
  expect(own.waypoints.map((one) => one.position)).toEqual([B]);
  expect(own.end?.position).toEqual(C);
  expect(own.publicName).not.toContain("Home"); // A name in a file can be private.
  expect(own.waypoints.every((one) => !one.isPublic)).toBe(true);
});

test("FR25: a start elsewhere adds the way there and back", async () => {
  follow([A, B, C], 4200);
  const read = { name: "R", points: [A, B, C], isRoute: false, more: 1 };
  const { own, start } = await fromFile(
    read,
    { name: "Zürich", position: [8.54, 47.38] },
    DEFAULT_ROADS,
  );
  expect(start.name).toBe("Zürich");
  expect(own.waypoints).toHaveLength(3);
  expect(own.end).toBeNull();
  expect(own.privatePlaces).toEqual([A, C]); // Where the file was recorded can be home.
  expect(own.notes.join(" ")).toMatch(/more than one ride.*other roads for about 4 km/);
});

test("QR14: a long track is thinned to what the server takes", async () => {
  const asked = follow([A, C]);
  const points = Array.from({ length: 30_000 }, (_, i): Position => [
    8 + i / 30_000 + (i % 2) / 2000,
    47,
  ]);
  await fromFile({ name: "R", points, isRoute: false, more: 0 }, null, DEFAULT_ROADS);
  expect(asked[0]!.points.length).toBeLessThanOrEqual(4000);
  expect(asked[0]!.points.length).toBeGreaterThan(1);
});

test("FR25: planned stops are used as they are", async () => {
  const asked = follow([]);
  const { own } = await fromFile(
    { name: "R", points: [A, B, C, A], isRoute: true, more: 0 },
    null,
    DEFAULT_ROADS,
  );
  expect(asked).toEqual([]);
  expect(own.waypoints.map((one) => one.position)).toEqual([B, C]);
  expect(own.end).toBeNull();
});

test("FR25: a file that goes nowhere is refused", async () => {
  await expect(
    fromFile({ name: "R", points: [A, A, A], isRoute: false, more: 0 }, null, DEFAULT_ROADS),
  ).rejects.toThrow(/same place/);
});

test("FR4: a new waypoint goes where it adds the least distance", () => {
  const stop = (position: Position): Waypoint => ({ name: "", position, isPublic: true });
  const start = { name: "S", position: [8, 47] as Position };
  const own: Own = {
    name: "",
    publicName: "",
    waypoints: [stop([9, 47]), stop([9, 46.5])],
    end: null,
    privatePlaces: [],
    notes: [],
  };
  const at = (position: Position) =>
    insert(own, start, stop(position)).findIndex((one) => one.position === position);
  expect([at([8.5, 47.01]), at([9.01, 46.8]), at([8.5, 46.7])]).toEqual([0, 1, 2]);
});
