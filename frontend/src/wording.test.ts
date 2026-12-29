import { readFileSync } from "node:fs";
import { expect, test, vi } from "vitest";
import type { Loop, Place } from "./api";
import { type Shared, toLink } from "./link";
import { hours } from "./Stops.svelte";
import { warnings, type Warning } from "./warnings";
import { outlook } from "./weather";

const SHARED: {
  cases: { name: string; loop: Loop; outlook: string; warnings: Warning[] }[];
  hours: { place: Place; text: string }[];
  link: string;
  closed_link: string;
} = JSON.parse(readFileSync("../backend/tests/wording.json", "utf8"));

test("FR40: the app and the chatbot use the same words for weather and dangers", () => {
  vi.useFakeTimers({ now: Date.parse("2027-07-03T07:00:00Z") });
  for (const one of SHARED.cases) {
    expect({ ...one, outlook: outlook(one.loop), warnings: warnings(one.loop) }).toEqual(one);
  }
  vi.useRealTimers();
});

test("FR40: the app and the chatbot name opening hours in the same way", () => {
  for (const { place, text } of SHARED.hours) expect(hours(place)).toBe(text);
});

test("FR39: the app and the chatbot make the same link", () => {
  const ride = {
    name: 'Über den Pass 🏍 "x"',
    meeting: "Shell",
    end: "Bern",
    date: "2027-07-03",
    time: "10:15",
    breakMinutes: 0,
    isFromLoop: true,
    roads: { curviness: "some", motorways: true, tolls: false, unpaved: true },
    stops: [
      [8.75, 47.13],
      [8.851234, 46.87],
      [7.44, 46.95],
    ],
  } satisfies Shared;
  const page = "https://dryline.example/";
  expect(toLink(ride, page)).toBe(SHARED.link);
  expect(toLink({ ...ride, includeClosed: true }, page)).toBe(SHARED.closed_link);
});
