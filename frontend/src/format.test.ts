import { expect, test } from "vitest";
import { MEASURE, swissDate } from "./format";

test("FR20: the day is the one in Switzerland, not the one of the phone's time zone", () => {
  expect(swissDate(Date.parse("2027-07-03T22:30:00Z"))).toBe("2027-07-04");
  expect(swissDate(Date.parse("2027-01-03T22:30:00Z"))).toBe("2027-01-03");
});

test.each([
  ["0.0 mm/h (up to 20%)", ["0.0 mm/h", "20%"]],
  ["2 h 53 min riding, 117 km", ["2 h", "53 min", "117 km"]],
  ["410–1948 m", ["410–1948 m"]],
  ["-2 to 16 °C", ["-2", "16 °C"]],
  ["up to 18 / 34 km/h", ["18 / 34 km/h"]],
  ["latest 13:20", ["13:20"]],
  ["3 minor roads, unknown", ["3"]],
])("FR24: the numbers of %j are found with their units, and no words", (text, numbers) => {
  const parts = text.split(MEASURE);
  expect(parts.filter((_, i) => i % 2)).toEqual(numbers);
  expect(parts.join("")).toBe(text); // Nothing is lost.
});
