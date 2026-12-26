import { expect, test } from "vitest";
import { nextSaturday } from "./format";
import { plainText, toSwissGrid } from "./swisstopo";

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
