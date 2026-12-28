import { readFileSync } from "node:fs";
import { expect, test } from "vitest";
import type { Forecast, Loop, Part } from "./api";
import { surprise } from "./surprise";

const { cases } = JSON.parse(readFileSync("../backend/tests/wording.json", "utf8")) as {
  cases: { loop: Loop }[];
};

function ride(id: string, forecast: Partial<Forecast> = {}, part: Partial<Part> = {}): Loop {
  const { loop } = cases[0]!;
  const now = new Date().toISOString();
  const calm = { ice: false, strong_gusts: false, thunderstorm: false };
  const good: Partial<Forecast> = { outlook: "dry", over: [], has_gaps: false, is_old: false };
  const parts = [{ ...loop.forecast.parts[0]!, ...calm, ...part }];
  const all = { ...loop.forecast, ...good, fetched: now, checked: now, parts, ...forecast };
  return { ...loop, id, passes: [], closed_road: null, forecast: all };
}

test("FR57, QR18: only a ride within the limits, known, and without a danger is a surprise", () => {
  const closed = {
    name: "Klausen",
    status: "closed",
    source: "",
    date: "2027-07-01",
    expires: null,
  };
  const road = { metres: 0, updated: "2027-07-01T00:00Z", is_part_time: false };
  const bad = [
    ride("over", { outlook: "over", over: ["rain"] }),
    ride("unknown", { outlook: "unknown" }),
    ride("gaps", { has_gaps: true }),
    ride("wet roads", { wet: { metres: null, earliest: null } }),
    ride("old", { is_old: true }),
    ride("ice", {}, { ice: true, temperature: 1 }),
    ride("storm", {}, { thunderstorm: true }),
    ride("gusts", {}, { strong_gusts: true, gusts: 80 }),
    { ...ride("closed"), passes: [closed] } as Loop,
    { ...ride("road"), closed_road: road },
  ];
  expect(surprise(bad, [])).toBeNull();
  for (const loop of bad) expect(surprise([loop], []), loop.id).toBeNull();
  const good = [ride("dry"), ride("within", { outlook: "within" })];
  for (const [chance, id] of [
    [0, "dry"],
    [0.99, "within"],
  ] as const)
    expect(surprise([...bad, ...good], [], () => chance)?.id).toBe(id);
  // The rider sees and confirms the other warnings, such as a pass with an unknown status.
  const unknown = { ...ride("pass"), passes: [{ ...closed, status: "unknown" }] } as Loop;
  expect(surprise([unknown], [])?.id).toBe("pass");
});

test("FR57: no ride repeats before all were shown, and never twice in a row", () => {
  const loops = ["a", "b", "c"].map((id) => ride(id));
  for (let seed = 0; seed < 50; seed++) {
    const shown: string[] = [];
    for (let i = 0; i < 9; i++) shown.push(surprise(loops, shown)!.id);
    for (const start of [0, 3, 6])
      expect(new Set(shown.slice(start, start + 3)).size, shown.join()).toBe(3);
    expect(shown.some((id, i) => id === shown[i + 1])).toBe(false);
  }
  expect(surprise([ride("only")], ["only"])?.id).toBe("only");
  // Two others got old after they were shown.
  const left = ["a", "d", "e"].map((id) => ride(id));
  for (const chance of [0, 0.5, 0.99])
    expect(surprise(left, ["a", "b", "c"], () => chance)?.id).not.toBe("a");
});
