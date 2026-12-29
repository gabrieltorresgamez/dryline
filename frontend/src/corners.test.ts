import { readdirSync, readFileSync } from "node:fs";
import { expect, test } from "vitest";

/** The track of the slider and the handle of the chart are round, but no circles. */
const EXCEPTIONS = ["RideForm.svelte: 0.25rem", "RideChart.svelte: 2px"];

/** Everything after "border-radius:", or after a corner such as "border-top-left-radius:". */
const otherCorners = (css: string) =>
  [...css.matchAll(/border(?:-\w+){0,2}-radius\s*:\s*([^;}"]+)/g)]
    .map((found) => found[1]!.trim())
    .filter((value) => !/^(?:(?:var\(--radius(?:-sm)?\)|0|50%)(?:\s+|$))+$/.test(value));

test("QR6: a box with corners of its own is noticed", () => {
  expect(otherCorners("a { border-radius: 8px; }")).toEqual(["8px"]);
  expect(otherCorners("a { border-radius: 0 var(--radius) 6px 0 }")).toHaveLength(1);
  expect(otherCorners("a { border-top-left-radius: 3px; border-end-end-radius: 1em; }")).toEqual([
    "3px",
    "1em",
  ]);
  expect(otherCorners("a { border-radius: 0 var(--radius) var(--radius-sm) 50%; }")).toEqual([]);
});

test("QR6: all boxes have the same corners", () => {
  const files = readdirSync("src", { recursive: true, encoding: "utf8" }).filter(
    (file) => /\.(css|svelte)$/.test(file) && !file.startsWith("torres/"),
  );
  expect(files).toContain("dryline.css");
  const others = files.flatMap((file) =>
    otherCorners(readFileSync(`src/${file}`, "utf8")).map((value) => `${file}: ${value}`),
  );
  expect(others.filter((other) => !EXCEPTIONS.includes(other))).toEqual([]);
});
