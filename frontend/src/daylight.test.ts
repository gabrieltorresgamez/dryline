import { afterEach, expect, test } from "vitest";
import { nextDaylight } from "./daylight";

const zone = process.env.TZ;
afterEach(() => {
  if (zone === undefined) delete process.env.TZ;
  else process.env.TZ = zone;
});

// The table of #142, but never before sunrise. The times are Swiss ones, one hour ahead of UTC in winter and two in summer.
const CASES: [now: string, date: string, leave: string, back: string][] = [
  ["2026-12-28T06:00+01:00", "2026-12-28", "08:30", "16:30"],
  ["2026-12-28T10:10+01:00", "2026-12-28", "11:00", "16:30"],
  ["2026-12-28T10:15+01:00", "2026-12-28", "11:30", "16:30"],
  ["2026-12-28T13:44+01:00", "2026-12-28", "14:30", "16:30"],
  ["2026-12-28T13:45+01:00", "2026-12-29", "08:30", "16:30"],
  ["2027-06-21T04:00+02:00", "2027-06-21", "06:00", "21:00"],
  ["2027-06-21T09:00+02:00", "2027-06-21", "10:00", "21:00"],
  ["2027-06-21T18:14+02:00", "2027-06-21", "19:00", "21:00"],
  ["2027-06-21T18:15+02:00", "2027-06-22", "06:00", "21:00"],
  ["2027-09-15T16:44+02:00", "2027-09-15", "17:30", "19:30"],
  ["2027-09-15T16:45+02:00", "2027-09-16", "07:30", "19:30"],
  // Around midnight, and at the end of the year
  ["2026-12-31T23:30+01:00", "2027-01-01", "08:30", "16:30"],
  ["2027-06-21T00:10+02:00", "2027-06-21", "06:00", "21:00"],
  // The clocks change in the night before, and one day later. Sunrise is at 07:15 and 07:07.
  ["2027-03-28T01:30+01:00", "2027-03-28", "07:30", "19:30"],
  ["2027-03-27T20:00+01:00", "2027-03-28", "07:30", "19:30"],
  ["2027-10-31T01:30+02:00", "2027-10-31", "07:30", "17:00"],
  ["2027-10-30T20:00+02:00", "2027-10-31", "07:30", "17:00"],
];

test.each(CASES)("FR1: at %s, the form starts with %s, %s to %s", (now, date, leave, back) =>
  expect(nextDaylight(Date.parse(now))).toEqual({ date, leave, back }),
);

test.each(["Pacific/Auckland", "America/Los_Angeles"])(
  "FR1: a device set to %s gets the same suggestions",
  (other) => {
    process.env.TZ = other;
    expect(new Date(CASES[0]![0]).getHours()).not.toBe(6);
    for (const [now, date, leave, back] of CASES)
      expect(nextDaylight(Date.parse(now))).toEqual({ date, leave, back });
  },
);
