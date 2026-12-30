import { expect, test } from "vitest";
import type { DayOutlook } from "./api";
import { agedDays, bestOf, forecastFrom, lookOf, nextDay, nextDays, noOutlook } from "./days";

const DRY: DayOutlook = {
  ...noOutlook("2027-07-03"),
  outlook: "dry",
  rank: [0, 0, 0, 0, 0, 0],
};
const word = (day: Partial<DayOutlook>) => lookOf({ ...DRY, ...day }).word;

test("FR56: one word for the best ride of a day, and a danger comes first", () => {
  expect(lookOf(DRY)).toEqual({ look: "cloud", word: "Dry" });
  expect(lookOf({ ...DRY, is_sunny: true })).toEqual({ look: "sun", word: "Dry" });
  expect(word({ outlook: "within" })).toBe("Within limits");
  expect(word({ outlook: "over", over: ["rain", "cold"] })).toBe("Rain");
  expect(word({ outlook: "over", over: ["cold"] })).toBe("Cold");
  expect(word({ outlook: "over", over: ["gusts"] })).toBe("Gusts");
  expect(word({ outlook: "unknown" })).toBe("Unknown");
  expect(word({ warnings: ["wet", "dark", "unknown", "closure"] })).toBe("Dry");
  for (const outlook of ["dry", "within", "over", "unknown"] as const) {
    expect(word({ outlook, warnings: ["ice"] })).toBe("Ice possible");
    expect(word({ outlook, warnings: ["gusts"] })).toBe("Strong gusts");
    expect(word({ outlook, warnings: ["gusts", "ice", "storm"] })).toBe("Storm possible");
    expect(word({ outlook, warnings: ["ice"], is_closed: true })).toBe("Closed");
  }
});

test("FR56: the next 5 days begin tomorrow once the rider would be back", () => {
  const noon = Date.parse("2027-07-03T10:00Z"); // 12:00 in Switzerland
  const all = ["03", "04", "05", "06", "07", "08"].map((day) => `2027-07-${day}`);
  expect(nextDays("2027-07-03", "17:00", noon)).toEqual(all.slice(0, 5));
  expect(nextDays("2027-07-04", "11:30", noon)).toEqual(all.slice(1));
  expect(nextDays("2027-07-08", "17:00", noon)).toEqual(all.slice(1)); // The forecast reaches it.
  expect(nextDays("2027-07-09", "17:00", noon)).toEqual(all.slice(0, 5));
  expect(nextDays("2027-12-31", "17:00", Date.parse("2027-12-30T23:30Z"))[0]).toBe("2027-12-31");
  expect(forecastFrom("2027-07-09")).toBe("2027-07-05");
});

test("FR30: a ride that is over opens today only if it still ends in time", () => {
  const at = (time: string) => Date.parse(`2027-07-03T${time}+02:00`);
  expect(nextDay("18:00", 3 * 3600, at("15:00"))).toBe("2027-07-03");
  expect(nextDay("18:00", 3 * 3600, at("15:01"))).toBe("2027-07-04");
  expect(nextDay("23:59", 3 * 3600, at("22:00"))).toBe("2027-07-04"); // Not after midnight
});

test("FR56, QR18: a day with an old forecast is unknown, but its danger stays", () => {
  const now = Date.parse("2027-07-03T12:00Z");
  const fresh = { ...DRY, checked: "2027-07-03T10:00:00Z" };
  const old = { ...DRY, checked: "2027-07-03T08:00:00Z" };
  expect(agedDays([fresh], now)[0]).toBe(fresh);
  expect(agedDays([fresh, old], now).map((day) => lookOf(day).word)).toEqual(["Dry", "Unknown"]);
  expect(word({ ...agedDays([{ ...old, warnings: ["ice"] }], now)[0] })).toBe("Ice possible");
});

test("FR56, QR18: the better ride of two answers counts, and a missing answer is never good", () => {
  const days = ["2027-07-03", "2027-07-04"];
  const good = { ...DRY, rank: [0, 0, 0, 0, -0.5, 0] };
  const wet: DayOutlook = { ...DRY, outlook: "over", over: ["rain"], rank: [2, 1, 0, 0, 0, 0] };
  expect(bestOf(days, [wet], [good])).toEqual([good]);
  expect(bestOf(days, [good], [wet])).toEqual([good]);
  expect(bestOf(days, [{ ...good, is_closed: true }], [wet])).toEqual([wet]);
  expect(bestOf(days, [wet], null)).toEqual([wet, noOutlook(days[1]!)]);
  expect(bestOf(days, [], [])).toEqual([]);

  const checked = new Date().toISOString();
  const old = { ...good, checked: new Date(Date.now() - 4 * 36e5).toISOString() };
  const fresh = { ...DRY, checked, rank: [0, 3, 0, 0, 0, 0] };
  expect(bestOf(days, [old], [fresh])).toEqual([fresh]);
  expect(bestOf(days, [old], [{ ...wet, checked }])[0]!.outlook).toBe("unknown");
});
