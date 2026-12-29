import { expect, test, vi } from "vitest";
import type { Forecast, Loop, Part, PassStatus, Position } from "./api";
import { ahead, headline, isBetter, restOf, riddenTo, whatsNext } from "./trip";

const at = (hour: number) => Date.UTC(2027, 6, 3, hour);
/** East on one road, a round trip to the north, and back on the same road. About 76 km each. */
const line: Position[] = [
  [8, 47],
  [9, 47],
  [9, 47.5],
  [8.9, 47.5],
  [8.9, 47],
  [8, 47],
];
const loop = {
  line,
  metres: 270_000,
  forecast: { departure: "2027-07-03T08:00:00Z", back: "2027-07-03T14:00:00Z" },
} as Loop;
const stop = (name: string, position: Position) => ({ name, position });
const stops = [
  stop("out", [8.5, 47]),
  stop("top", [9, 47.5]),
  stop("home", [8.4, 47]), // On the way back
];
const names = (here: Position, hour: number, isOut = false) =>
  ahead(loop, stops, riddenTo(loop, here, at(hour), isOut)).map(({ name }) => name);

test("FR20: only the stops that are still ahead are left", () => {
  expect(names([8, 47], 8)).toEqual(["out", "top", "home"]);
  expect(names([9.001, 47.3], 10)).toEqual(["top", "home"]); // A little beside the road
  expect(names([9, 47.5], 11)).toEqual(["home"]); // Reached
  expect(names([8.9, 47.2], 12)).toEqual(["home"]);
});

test("FR20: on a road that is ridden twice, the time tells which one it is", () => {
  expect(names([8.2, 47], 8)).toEqual(["out", "top", "home"]);
  expect(names([8.7, 47], 9)).toEqual(["top", "home"]);
  expect(names([8.7, 47], 13)).toEqual(["home"]);
  expect(names([8.2, 47], 15)).toEqual([]);
  // Or the rider, who can be late
  expect(names([8.2, 47], 15, true)).toEqual(["out", "top", "home"]);
});

test("FR20: less danger is better on the way, but more sun alone isn't", () => {
  const ranked = (...rank: number[]) =>
    ({ passes: [], closed_road: null, forecast: { rank } }) as unknown as Loop;
  expect(isBetter(ranked(0, 0, 1, 0, -0.4, 0), ranked(0, 0, 1, 0, 0.7, 1))).toBe(false);
  expect(isBetter(ranked(0, 0, 0, 0, 2, 2), ranked(0, 0, 1, 0, -0.9, 0))).toBe(true);
  // Waiting for a closed pass is no way to go on, also with less rain.
  const closed = { ...ranked(0, 0, 0, 0, 0, 0), passes: [pass("Klausen", [9, 47.35], "closed")] };
  expect(isBetter(closed, { ...closed, ...ranked(2, 0, 0, 0, 0, 0), passes: closed.passes })).toBe(
    false,
  );
});

const PART = {
  from_metres: 0,
  to_metres: 30_000,
  earliest: "2027-07-03T12:15:00Z",
  latest: "2027-07-03T12:45:00Z",
  rain: 0,
  least_rain: 0,
  rain_probability: 5,
  temperature: 14,
  gusts: 10,
  thunderstorm: false,
  ice: false,
  strong_gusts: false,
  is_complete: true,
};
const pass = (name: string, position: Position, status = "open") =>
  ({ name, status, date: "2027-07-01", lon: position[0], lat: position[1] }) as PassStatus;
/** Dry, with a pass after about 114 km. */
const dry = {
  ...loop,
  passes: [pass("Klausen", [9, 47.35])],
  unknown_heights: [],
  possible_closures: [],
  closed_road: null,
  places: [],
  fuel: null,
  forecast: {
    ...loop.forecast,
    outlook: "dry",
    over: [],
    is_old: false,
    has_gaps: false,
    fetched: "2027-07-03T08:00:00Z",
    wet: null,
    sunset: null,
    sunrise: null,
    parts: [
      PART,
      { ...PART, from_metres: 100_000, to_metres: 130_000 },
      { ...PART, from_metres: 130_000, to_metres: 270_000 },
    ],
  },
} as unknown as Loop;
const withForecast = (forecast: Partial<Forecast>, more: Partial<Loop> = {}) => ({
  ...dry,
  ...more,
  forecast: { ...dry.forecast, ...forecast },
});
const BAN = {
  when: "on Sundays",
  source: "https://x.ch",
  date: "2027-01-02",
  days: ["2027-07-04"],
  arrival: "2027-07-04T12:15:00Z",
  next_day: null,
};
/** With this weather on the pass. */
const onPass = (part: Partial<Part>, forecast: Partial<Forecast> = {}) =>
  withForecast({
    parts: dry.forecast.parts.with(1, { ...dry.forecast.parts[1]!, ...part }),
    ...forecast,
  });

test("FR20: the server gets the rest of the planned way, with few points", () => {
  expect(restOf(line, 0)).toEqual(line);
  expect(restOf(line, 100_000)).toEqual(line.slice(1)); // From the point before
  expect(restOf(line, 300_000)).toEqual([]);
  const winding = Array.from({ length: 5000 }, (_, i): Position => [
    8 + i / 5000,
    47 + (i % 2) / 1500,
  ]);
  const few = restOf(winding, 0);
  expect(few.length).toBeLessThanOrEqual(750);
  expect(few.at(-1)).toEqual([8.9998, 47.00067]);
});

test("FR20: the headline says what, where, and when, and the worst comes first", () => {
  vi.useFakeTimers({ now: Date.parse("2027-07-03T09:00:00Z") });
  const say = (loop: Loop) => headline(loop, true);
  expect(say(dry)).toBe("Dry all the way home");
  expect(headline(dry, false)).toBe("Dry all the way");
  expect(say(onPass({ thunderstorm: true, rain: 4 }, { outlook: "over", over: ["rain"] }))).toBe(
    "Thunderstorm on the Klausen around 14:15",
  );
  expect(say(onPass({ ice: true, temperature: 1 }))).toBe(
    "Ice possible on the Klausen around 14:15",
  );
  expect(say(onPass({ strong_gusts: true }))).toBe("Strong gusts on the Klausen around 14:15");
  expect(say(onPass({ rain: 1 }, { outlook: "over", over: ["rain"] }))).toBe(
    "Rain on the Klausen around 14:15",
  );
  expect(say(onPass({ temperature: 4 }, { outlook: "over", over: ["cold"] }))).toBe(
    "4 °C on the Klausen around 14:15",
  );
  expect(say(onPass({ gusts: 50 }, { outlook: "over", over: ["gusts"] }))).toBe(
    "Gusts on the Klausen around 14:15",
  );
  expect(say(onPass({ rain: 0.2 }, { outlook: "within" }))).toBe(
    "Rain within your limits on the Klausen around 14:15",
  );
  const far = withForecast({
    parts: [PART, { ...PART, from_metres: 200_000, to_metres: 230_000, thunderstorm: true }],
  });
  expect(say(far)).toBe("Thunderstorm in 200 km around 14:15");
  const closed = { passes: [pass("Klausen", [9, 47.35], "closed")] };
  expect(say({ ...onPass({ thunderstorm: true }), ...closed })).toBe("The Klausen is closed");
  const banned = { passes: [{ ...pass("Klausen", [9, 47.35], "open"), ban: BAN }] };
  expect(say({ ...onPass({ thunderstorm: true }), ...banned })).toBe(
    "The Klausen is closed to motorcycles when you get there",
  );
  expect(whatsNext(withForecast({}, banned), 0, "Home")[0]!.about[1]).toBe(
    "Closed to motorcycles on Sundays, as of 2 January 2027",
  );
  vi.useRealTimers();
});

test("QR18: the headline never says dry if something is old, missing, or unknown", () => {
  vi.useFakeTimers({ now: Date.parse("2027-07-03T09:00:00Z") });
  const road = { metres: 40_000, updated: "2027-07-03T08:00:00Z", is_part_time: false };
  const doubtful: Loop[] = [
    withForecast({ is_old: true, outlook: "unknown" }),
    withForecast({ is_old: true }),
    withForecast({ fetched: "2027-07-03T05:00:00Z" }), // Older than 3 hours by now
    withForecast({ has_gaps: true }),
    withForecast({ outlook: "unknown", parts: [] }),
    withForecast({ wet: { metres: null, earliest: null } }),
    withForecast({ wet: { metres: 5_000, earliest: "2027-07-03T10:00:00Z" } }),
    withForecast({ sunset: "2027-07-03T19:00:00Z" }),
    withForecast({ sunrise: "2027-07-03T04:00:00Z" }),
    { ...dry, passes: [pass("Klausen", [9, 47.35], "unknown")] },
    { ...dry, unknown_heights: [{ metres: 40_000, height: 1800 }] },
    { ...dry, possible_closures: [road] },
    { ...dry, closed_road: road },
  ];
  const said = doubtful.map((one) => headline(one, true));
  expect(said.filter((one) => /dry|within/i.test(one))).toEqual([]);
  expect(said[2]).toBe("The forecast is old, so it may rain");
  expect(said[9]).toBe("The Klausen may be closed");
  expect(said[12]).toBe("A road is closed in 40 km");
  vi.useRealTimers();
});

test("FR20: a way without closed or unknown passes is better if the weather is the same", () => {
  const one = (status: string, rank: number[]) =>
    ({ closed_road: null, passes: [{ status }], forecast: { rank } }) as Loop;
  const same = [0, 0, 0, 0, 0, 0];
  expect(isBetter(one("open", [2, 0, 0, 0, 0, 0]), one("closed", same))).toBe(true);
  expect(isBetter(one("closed", same), one("open", [2, 0, 0, 0, 0, 0]))).toBe(false);
  expect(isBetter(one("open", same), one("unknown", same))).toBe(true);
  expect(isBetter(one("unknown", same), one("open", same))).toBe(false);
  expect(isBetter(one("open", [2, 0, 0, 0, 0, 0]), one("unknown", same))).toBe(false);
});

test("FR20, QR18: what comes next leaves out what is behind, and names what isn't known", () => {
  const passes = [
    pass("Twice", [8.2, 47]),
    pass("Behind", [8.95, 47]),
    pass("Klausen", [9, 47.35], "unknown"),
  ];
  const old = { name: "Old", status: "open", date: "2027-07-01" } as PassStatus; // No place
  const next = whatsNext(withForecast({}, { passes: [...passes, old] }), 100_000, "Home");
  expect(next.map(({ name }) => name)).toEqual([
    "Klausen",
    "Twice", // On the way back too
    "Old",
    "No fuel station is known ahead",
    "Home",
  ]);
  expect(next[0]).toMatchObject({
    time: "14:30",
    about: ["Status unknown", expect.stringContaining("Rain")],
  });
  expect(next[2]).toMatchObject({
    time: null,
    about: [expect.stringMatching(/^Open/), "Weather unknown"],
  });
  const none = whatsNext(withForecast({ parts: [] }), 0, "Home");
  expect(none.map(({ time }) => time)).toEqual([null, null, null]);
});
