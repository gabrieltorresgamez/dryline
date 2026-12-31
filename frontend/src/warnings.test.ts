import { readFileSync } from "node:fs";
import { expect, test } from "vitest";
import type { Loop } from "./api";
import { INK, PAPER, RIDE } from "./cardmap";
import { byUrgency, levelOf, onCard, type Title, warnings } from "./warnings";

const { cases } = JSON.parse(readFileSync("../backend/tests/wording.json", "utf8")) as {
  cases: { loop: Loop }[];
};

test("FR18: what can end or endanger the ride is a danger, and everything else a caution", () => {
  const dangers: Title[] = [
    "Closed",
    "Closed road",
    "Thunderstorm possible",
    "Ice possible",
    "Strong gusts",
  ];
  const cautions: Title[] = [
    "Pass status unknown",
    "Possible closure on the way",
    "High road with unknown status",
    "Wet roads possible",
    "Before sunrise",
    "After sunset",
    "Fuel may not last",
    "Old forecast",
    "Incomplete forecast",
    "Old list of closed roads",
    "No list of closed roads",
    "Close to your start",
    "Google gets this route",
    "Google may choose other roads",
  ];
  for (const title of dangers) expect(levelOf(title), title).toBe("danger");
  for (const title of cautions) expect(levelOf(title), title).toBe("caution");
  // The type check refuses a warning that has no level.
  // @ts-expect-error
  expect(levelOf("Something new")).toBeUndefined();
});

test("FR18: dangers come first in the ride, on its card, and in the question", () => {
  const all = cases.map(({ loop }) => loop).filter((loop) => warnings(loop).length > 3);
  const mixed = { ...all[0]!, passes: all.at(-1)!.passes }; // The weather of one, the roads of another
  const levels = (titles: { title: Title }[]) => titles.map(({ title }) => levelOf(title));
  const expected = levels(warnings(mixed)).toSorted().toReversed();
  expect(new Set(expected).size).toBe(2);
  expect(levels(warnings(mixed))).toEqual(expected);
  expect(levels(onCard(mixed, 9).shown)).toEqual(expected);
  const question = byUrgency([{ title: "Google gets this route", text: "" }, ...warnings(mixed)]);
  expect(question.findIndex(({ title }) => title === "Google gets this route")).toBe(
    expected.filter((level) => level === "danger").length,
  );
});

/** What a theme sets, after what all themes start with. */
function colours(theme: string): Record<string, string> {
  const css = ["torres/tokens.css", "dryline.css"].map((file) =>
    readFileSync(`src/${file}`, "utf8"),
  );
  const found: Record<string, string> = {};
  for (const [, selector, body] of css.join("\n").matchAll(/^([^{}]+?) \{([^}]*)\}/gm))
    if (/:root/.test(selector!) || selector!.includes(`"${theme}"`))
      for (const [, name, value] of body!.matchAll(/--([\w-]+): (#\w{6});/g)) found[name!] = value!;
  return found;
}

function light(colour: string) {
  const [r, g, b] = [1, 3, 5].map((at) => {
    const one = parseInt(colour.slice(at, at + 2), 16) / 255;
    return one <= 0.04045 ? one / 12.92 : ((one + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!;
}

test("QR6, FR24: the maps draw the rides in the colours of each theme", () => {
  for (const [theme, ride] of Object.entries(RIDE)) {
    const set = colours(theme);
    const other = theme === "dark" ? set["ink-muted"] : set.border; // As `--other`
    expect(ride, theme).toEqual({ route: set.accent, halo: set.canvas, other });
  }
  expect([INK, PAPER]).toEqual([colours("light").ink, colours("light").canvas]);
});

/** As in WCAG 2.2 */
function contrast(a: string, b: string) {
  const [less, more] = [light(a), light(b)].sort((x, y) => x - y);
  return (more! + 0.05) / (less! + 0.05);
}

test.each([
  ["light", 4.5, 3],
  ["dark", 4.5, 3],
  ["hc-light", 7, 4.5],
  ["hc-dark", 7, 4.5],
])("QR6: warnings can be read in the theme %s", (theme, text, line) => {
  const set = colours(theme);
  expect(set.canvas).toBeTruthy();
  for (const level of ["danger", "caution"]) {
    const [ground, edge] = [set[level]!, set[`${level}-line`]!];
    expect(contrast(set.ink!, ground)).toBeGreaterThan(text);
    expect(contrast(edge, ground)).toBeGreaterThan(line);
    expect(contrast(edge, set.canvas!)).toBeGreaterThan(line);
  }
});

test("QR6: links inside warnings keep ink contrast instead of the colour of links", () => {
  const css = readFileSync("src/Warning.svelte", "utf8");
  expect(css).toMatch(/\.warning\s+:global\(a\)\s*\{[^}]*color:\s*inherit/);
});
