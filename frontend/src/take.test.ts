import { readFileSync } from "node:fs";
import { expect, test } from "vitest";
import type { Forecast, Loop, Part } from "./api";
import { toTake } from "./take";

const { cases } = JSON.parse(readFileSync("../backend/tests/wording.json", "utf8")) as {
  cases: { loop: Loop }[];
};
const MILD: Partial<Part> = { rain: 0, rain_probability: 0, temperature: 18, thunderstorm: false };

function take(parts: Partial<Part>[], forecast: Partial<Forecast> = {}): string[] {
  const loop = cases[0]!.loop;
  const now = new Date().toISOString();
  const all = parts.map((part) => ({ ...loop.forecast.parts[0]!, ...MILD, ...part }));
  const known = { has_gaps: false, is_old: false, fetched: now, checked: now };
  return toTake({ ...loop, forecast: { ...loop.forecast, ...known, parts: all, ...forecast } }).map(
    ({ name }) => name,
  );
}

const NOTHING = ["Nothing extra for this forecast"];
const INCOMPLETE = ["Forecast incomplete: pack for cold and rain"];

test("FR59: each value has its limit, and one place on the ride is enough", () => {
  expect(take([{}, {}])).toEqual(NOTHING);
  expect(take([{}, { temperature: 10.5 }])).toEqual(NOTHING);
  expect(take([{}, { temperature: 10.4 }])).toEqual(["Warm gloves", "Extra layer"]); // Shown as 10
  expect(take([{}, { warmest: 27.4 }])).toEqual(NOTHING);
  expect(take([{}, { warmest: 27.5 }])).toEqual(["Plenty of water"]); // Shown as 28
  expect(take([{}, { temperature: 28 }])).toEqual(["Plenty of water"]); // Saved by an older version
  expect(take([{}, { rain_probability: 29 }])).toEqual(NOTHING);
  expect(take([{}, { rain_probability: 30 }])).toEqual(["Rain gear", "Waterproof gloves"]);
  expect(take([{}, { rain: 0.1 }])).toEqual(["Rain gear", "Waterproof gloves"]);
  expect(take([{}, { thunderstorm: true }])).toEqual(["Rain gear", "Waterproof gloves"]);
});

test("FR59: several at once are at most three, and cold and rain come before heat", () => {
  const cold = { temperature: 5 };
  const hot = { temperature: 30 };
  const wet = { rain: 1 };
  const all = ["Rain gear", "Warm, waterproof gloves", "Extra layer"];
  expect(take([cold, wet])).toEqual(all);
  expect(take([cold, hot])).toEqual(["Warm gloves", "Extra layer", "Plenty of water"]);
  expect(take([wet, hot])).toEqual(["Rain gear", "Waterproof gloves", "Plenty of water"]);
  expect(take([cold, wet, hot])).toEqual(all);
});

test("QR18: with gaps or an old forecast, the rider packs for cold and rain", () => {
  expect(take([{}], { has_gaps: true })).toEqual(INCOMPLETE);
  expect(take([{}], { is_old: true })).toEqual(INCOMPLETE);
  const before = new Date(Date.now() - 4 * 3600e3).toISOString();
  expect(take([{}], { fetched: before, checked: before })).toEqual(INCOMPLETE);
  expect(take([])).toEqual(INCOMPLETE);
  // The app also warns that the roads can be wet.
  expect(take([{}], { wet: { metres: null, earliest: null } })).toEqual(INCOMPLETE);
  expect(take([{}], { wet: { metres: 0, earliest: null } })).toEqual(NOTHING);
  for (const missing of ["rain", "temperature", "rain_probability"] as const)
    expect(take([{}, { [missing]: null }]), missing).toEqual(INCOMPLETE);
});
