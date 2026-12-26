import { afterEach, expect, test, vi } from "vitest";
import { nextSaturday } from "./format";
import { plainText, searchPlaces, toSwissGrid } from "./swisstopo";

test.each([
  ["<i>Ort</i> <b>Sattelegg</b> (SZ) - Einsiedeln", "Sattelegg (SZ) - Einsiedeln"],
  ["<b>Zürich\n</b> (ZH) - Dübendorf,Zollikon,Kilchberg (ZH)", "Zürich (ZH)"],
  ["Moosstrasse # <b>8840 Trachslau</b>", "Moosstrasse, 8840 Trachslau"],
  ["Bahnhofplatz 1 <b>8001 Zürich</b>", "Bahnhofplatz 1, 8001 Zürich"],
  ["<img src=x onerror=alert(1)><b>Bern</b>", "Bern"],
])("place names are plain text: %s", (html, text) => expect(plainText(html)).toBe(text));

test("Swiss grid: the old observatory in Bern is the origin", () => {
  const [east, north] = toSwissGrid([7.438632, 46.951083]);
  expect(Math.abs(east - 2_600_000)).toBeLessThan(2);
  expect(Math.abs(north - 1_200_000)).toBeLessThan(2);
});

test("the date starts with the next Saturday", () => {
  expect(nextSaturday(new Date(2026, 11, 26, 10))).toBe("2026-12-26");
  expect(nextSaturday(new Date(2026, 11, 27, 10))).toBe("2027-01-02");
});

afterEach(() => vi.unstubAllGlobals());

test("the town comes before the middle of its municipality, which can be on a mountain", async () => {
  const town = { origin: "gazetteer", objectclass: "TLM_SIEDLUNGSNAME" };
  const found = [
    { origin: "gg25", label: "<b>Chur (GR)</b>", lon: 9.5165, lat: 46.8324 },
    { origin: "gg25", label: "<b>Davos (GR)</b>", lon: 9.8491, lat: 46.764 },
    { origin: "gg25", label: "<b>Glarus (GL)</b>", lon: 8.9743, lat: 47.025 },
    { ...town, label: "<b>Chur\n</b> (GR) - Churwalden,Chur", lon: 9.5248, lat: 46.8558 },
    { ...town, label: "<i>Ort</i> <b>Davos Platz</b> (GR) - Davos", lon: 9.8208, lat: 46.7929 },
    { ...town, label: "<b>Glarus</b> (GL) - Glarus", lon: 9.0645, lat: 47.0424 },
  ];
  vi.stubGlobal("fetch", async () => Response.json({ results: found.map((attrs) => ({ attrs })) }));
  expect(await searchPlaces("x", new AbortController().signal)).toEqual([
    { name: "Chur (GR)", position: [9.5248, 46.8558] },
    { name: "Davos Platz (GR) - Davos", position: [9.8208, 46.7929] },
    { name: "Glarus (GL) - Glarus", position: [9.0645, 47.0424] },
    { name: "Davos (GR), middle of the area", position: [9.8491, 46.764] },
  ]);
});
