import { readdirSync, readFileSync } from "node:fs";
import { expect, test } from "vitest";
import { checksum } from "./link";
import { byName, fromPassportLink, PASSES, search, suggest, toPassportLink } from "./passport";

const PAGE = "https://dryline.example/";
const link = (...stamps: string[]) => toPassportLink(stamps, PAGE).slice(PAGE.length);
const made = (text: string, version = "1") =>
  `#passes=${version}.${text}.${checksum(version + text)}`;

test("FR58: each pass keeps its place in the links, also if passes are added or dropped", () => {
  // Only ever add passes at the end of passes.json. A change here breaks the links of the riders.
  const first = PASSES.slice(0, 90).map(({ id }) => id);
  expect(checksum(first.join())).toBe("yjuzse");
  expect(new Set(PASSES.map(({ id }) => id)).size).toBe(PASSES.length);
});

test("FR58: the passport has all passes of the app, with their names and places", () => {
  const folder = "../content/passes";
  for (const file of readdirSync(folder)) {
    const text = readFileSync(`${folder}/${file}`, "utf8");
    const value = (name: string) => text.match(new RegExp(`^${name} = "?([^"\\n]+)`, "m"))![1];
    const id = file.replace(".toml", "");
    expect(
      PASSES.find((one) => one.id === id),
      `Add ${id} at the end of frontend/src/passes.json`,
    ).toEqual({ id, name: value("name"), lon: Number(value("lon")), lat: Number(value("lat")) });
  }
});

test("FR58: a link holds all stamps, and gives them back", () => {
  const all = PASSES.map(({ id }) => id);
  for (const stamps of [["klausen"], ["aecherli", all.at(-1)!], all]) {
    expect(fromPassportLink(link(...stamps)).sort()).toEqual([...stamps].sort());
  }
  expect(link(...all).length).toBeLessThan(40);
  // Of a pass that this version doesn't know
  expect(fromPassportLink(link("klausen", "somewhere-new"))).toEqual(["klausen"]);
});

test("FR58: a link from an older and shorter list still works", () => {
  expect(fromPassportLink(made("Aw"))).toEqual([PASSES[0]!.id, PASSES[1]!.id]);
});

test("FR58, QR14: a damaged link is refused, and one from a newer version says so", () => {
  const good = link("klausen", "furka");
  for (const bad of [
    good.slice(0, -1),
    good.replace("1.", "2."),
    `${good}x`,
    `${good}.x`,
    made("%%"),
    made("A"),
    made("AAAA"), // No pass at all
    made(`Aw${"A".repeat(300)}`), // Too long
    made("Aw", "x"),
    "#passes=",
  ])
    expect(() => fromPassportLink(bad), bad).toThrow("damaged");
  expect(() => fromPassportLink(made(`${"A".repeat(80)}_w`))).toThrow("newer version");
  expect(() => fromPassportLink(made("Aw", "2"))).toThrow("newer version");
});

test("FR58: the search doesn't need accents, and the list is in order", () => {
  const names = (text: string) => search(byName, text).map(({ name }) => name);
  for (const text of ["flue", "Flüe", " FLUE "]) expect(names(text), text).toContain("Flüela");
  for (const text of ["ach", "aech", "Äch"]) expect(names(text), text).toContain("Ächerli");
  expect(names("croix ju")).toHaveLength(1);
  expect(names("nowhere")).toEqual([]);
  expect(names("")).toHaveLength(PASSES.length);
  expect(names("")[0]).toBe("Ächerli");
});

test("FR62: the pass with exactly this name comes first", () => {
  expect(suggest(byName, "ricken").map(({ name }) => name)).toEqual(["Ricken", "Oberricken"]);
  expect(suggest(byName, "a")).toHaveLength(6);
});
