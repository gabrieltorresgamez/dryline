import { expect, test } from "vitest";
import { swissDate } from "./format";

test("FR20: the day is the one in Switzerland, not the one of the phone's time zone", () => {
  expect(swissDate(Date.parse("2027-07-03T22:30:00Z"))).toBe("2027-07-04");
  expect(swissDate(Date.parse("2027-01-03T22:30:00Z"))).toBe("2027-01-03");
});
