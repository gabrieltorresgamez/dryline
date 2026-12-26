import { expect, test } from "vitest";
import { tilesAlong } from "./offline";

test("FR46: the map along a ride has every tile that it crosses, also between far points", () => {
  const tiles = tilesAlong([
    [8.54, 47.38],
    [9.53, 46.85],
  ]);
  const closest = tiles.filter((url) => url.includes("ch.swisstopo.base.vt/v1.0.0/11/"));
  expect(closest[0]).toMatch(/\/11\/1072\/717.pbf$/);
  const columns = new Set(closest.map((url) => Number(url.split("/").at(-2))));
  expect([...columns].sort()).toEqual([1072, 1073, 1074, 1075, 1076, 1077, 1078]);
  expect(tiles.length).toBeLessThan(80);
  expect(new Set(tiles).size).toBe(tiles.length);
});
