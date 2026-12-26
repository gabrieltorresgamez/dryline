import type { Position } from "./api";

/** The service worker looks into the same caches. */
const MAP = "map";
const TILES = "map-tiles";
const HOST = "https://vectortiles.geo.admin.ch";
const MAP_HOSTS = /^https:\/\/vectortiles\d?\.geo\.admin\.ch\//; // The same files are on all.
const TILE = /\/tiles\/.*\.pbf$/; // Letters are in .pbf files too.
const SOURCES = ["ch.swisstopo.base.vt", "ch.swisstopo.relief.vt"];
const FIRST_ZOOM = 6;
/** One more would be three times as much to download. */
export const LAST_ZOOM = 11;
const AT_ONCE = 6;

/** The map tiles that a way crosses, about 14 MB for 230 km. */
export function tilesAlong(line: Position[]): string[] {
  const found = new Set<string>();
  for (let zoom = FIRST_ZOOM; zoom <= LAST_ZOOM; zoom++) {
    const size = 2 ** zoom;
    let last: [number, number] | undefined;
    for (const [lon, lat] of line) {
      const x = ((lon + 180) / 360) * size;
      const y = ((1 - Math.asinh(Math.tan((lat * Math.PI) / 180)) / Math.PI) / 2) * size;
      // Long straight parts have no points in between.
      const steps = last
        ? Math.ceil(Math.max(Math.abs(x - last[0]), Math.abs(y - last[1])) * 4)
        : 0;
      for (let i = 0; i <= steps; i++) {
        const part = steps ? i / steps : 1;
        const column = Math.floor(last ? last[0] + (x - last[0]) * part : x);
        const row = Math.floor(last ? last[1] + (y - last[1]) * part : y);
        found.add(`${zoom}/${column}/${row}`);
      }
      last = [x, y];
    }
  }
  return SOURCES.flatMap((source) =>
    [...found].map((tile) => `${HOST}/tiles/${source}/v1.0.0/${tile}.pbf`),
  );
}

/** Downloads the map along a ride. Fails if the browser or the network doesn't allow it. */
export async function keepMap(line: Position[]): Promise<void> {
  if (!("caches" in window) || !navigator.serviceWorker?.controller) throw new Error("no offline");
  void navigator.storage?.persist?.(); // Some browsers otherwise clean up after a while.
  const [map, tiles] = await Promise.all([caches.open(MAP), caches.open(TILES)]);
  // The style, signs, and letters that the page has used so far.
  const used = performance
    .getEntriesByType("resource")
    .map(({ name }) => name)
    .filter((url) => MAP_HOSTS.test(url) && !TILE.test(url))
    .map((url) => url.replace(MAP_HOSTS, `${HOST}/`));
  await Promise.all([...new Set(used)].map((url) => map.add(url)));
  const open = tilesAlong(line);
  await Promise.all(
    Array.from({ length: AT_ONCE }, async () => {
      for (let url = open.pop(); url; url = open.pop()) {
        if (await tiles.match(url)) continue;
        const answer = await fetch(url);
        // Some tiles are empty at the edge of the country, and don't exist.
        if (answer.ok) await tiles.put(url, answer);
        else if (answer.status !== 404) throw new Error(`tile failed: ${answer.status}`);
      }
    }),
  );
}

/** Removes the map of deleted rides, but not what the others still need. */
export async function dropMaps(remaining: Position[][]): Promise<void> {
  if (!("caches" in window)) return;
  const needed = new Set(remaining.flatMap(tilesAlong));
  const tiles = await caches.open(TILES);
  for (const { url } of await tiles.keys()) if (!needed.has(url)) await tiles.delete(url);
}
