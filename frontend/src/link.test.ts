import { expect, test } from "vitest";
import { DEFAULT_ROADS, type Roads } from "./api";
import { fromLink, MAX_LINK, type Shared, toLink } from "./link";

const RIDE: Shared = {
  name: "Klausen, über den Pass 🏍",
  meeting: "Shell Einsiedeln",
  end: null,
  date: "2027-07-03",
  time: "10:15",
  breakMinutes: null,
  isFromLoop: true,
  roads: DEFAULT_ROADS,
  stops: [
    [8.75, 47.13],
    [8.85123, 46.87],
    [8.75, 47.13],
  ],
};
const PAGE = "https://dryline.example/";
const hash = (ride: Shared) => new URL(toLink(ride, PAGE)).hash;

test("FR27: a link brings back the whole ride, and all of it is after the #", () => {
  expect(fromLink(hash(RIDE))).toEqual(RIDE);
  const roads: Roads = { curviness: "some", motorways: true, tolls: false, unpaved: true };
  const oneWay = { ...RIDE, end: "Bern", breakMinutes: 0, isFromLoop: false, roads };
  expect(fromLink(hash(oneWay))).toEqual(oneWay);
  const ahead = { ...RIDE, includeClosed: true }; // FR21
  expect(fromLink(hash(ahead))).toEqual(ahead);
  const url = new URL(toLink(RIDE, PAGE));
  expect([url.pathname, url.search]).toEqual(["/", ""]);
});

test("FR45: the longest possible ride stays under 4,000 characters", () => {
  const name = "🏍".repeat(200);
  const stops = Array.from({ length: 52 }, (_, i): [number, number] => [10.12345 + i / 1e5, 47.12]);
  const link = toLink({ ...RIDE, name, meeting: name, end: name, stops }, PAGE);
  expect(link.length).toBeLessThan(MAX_LINK);
  expect(fromLink(new URL(link).hash).stops).toHaveLength(52);
});

test("FR45: every damaged character is found, and other versions are named", () => {
  const good = hash(RIDE);
  for (let i = "#ride=2.".length; i < good.length; i++) {
    const damaged = good.slice(0, i) + (good[i] === "A" ? "B" : "A") + good.slice(i + 1);
    expect(() => fromLink(damaged)).toThrow(/damaged/);
  }
  expect(() => fromLink(good.slice(0, -20))).toThrow(/damaged/);
  expect(() => fromLink("#ride=")).toThrow(/damaged/);
  expect(() => fromLink(`${good}.more`)).toThrow(/damaged/);
  expect(() => fromLink(good.replace("#ride=2.", "#ride=3."))).toThrow(/another version/);
});

test("QR14: nothing in a link is trusted", () => {
  const bad: Partial<Record<keyof Shared, unknown>>[] = [
    { date: "2027-13-45" },
    { date: "2027-02-30" },
    { meeting: "" },
    {
      stops: [
        [8.75, 47.13],
        [8.75, 150],
      ],
    },
    { date: "tomorrow" },
    { time: "25:00" },
    { breakMinutes: -5 },
    { isFromLoop: 1 },
    { includeClosed: 1 },
    { stops: [[8.75, 47.13]] },
    { stops: Array(53).fill([8.75, 47.13]) },
    {
      stops: [
        [8.75, 47.13],
        [900, 47],
      ],
    },
    {
      stops: [
        [8.75, 47.13],
        [NaN, 47],
      ],
    },
  ];
  for (const one of bad) {
    expect(() => fromLink(hash({ ...RIDE, ...one } as Shared)), JSON.stringify(one)).toThrow(
      /damaged/,
    );
  }
});
