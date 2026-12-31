import { tick } from "svelte";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/svelte";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import {
  type DayOutlook,
  DEFAULT_ROADS,
  type Forecast,
  type Loop,
  type Part,
  type Suggestions,
} from "./api";
import App from "./App.svelte";
import Rain from "./Rain.svelte";
import { noOutlook } from "./days";
import { isoDate } from "./format";
import { gpx, readGpx, thin } from "./gpx";
import { fromLink, type Shared, toLink } from "./link";
import { PASSES, toPassportLink } from "./passport";
import {
  DEFAULT_PREFERENCES,
  everything,
  keepStart,
  loadPreferences,
  loadRides,
  loadStamps,
  loadStart,
  type Saved,
} from "./saved";
import { aged, conditions, degrees, rainRange, sunAlong } from "./weather";
import { brief } from "./warnings";

let onMap: {
  loops: Loop[];
  pointed: Loop | null;
  onselect?: (loop: Loop) => void;
  onmove?: (i: number, position: [number, number]) => void;
  marked: number;
  onpick: (position: [number, number]) => boolean;
  chosen: string[] | null;
  onchoose: (id: string) => void;
}; // What the map is told
vi.mock("./RideMap.svelte", async (original) => {
  const { default: RideMap } = await original<{ default: (...all: unknown[]) => unknown }>();
  return { default: (at: unknown, props: typeof onMap) => RideMap(at, (onMap = props)) };
});

const PART: Part = {
  from_metres: 0,
  to_metres: 100_000,
  earliest: "2027-07-03T08:30:00Z",
  latest: "2027-07-03T10:30:00Z",
  rain: 0,
  least_rain: 0,
  rain_probability: 10,
  temperature: 12,
  gusts: 20,
  wind: 12,
  wind_from: 225,
  sun: "mixed",
  thunderstorm: false,
  ice: false,
  strong_gusts: false,
  is_complete: true,
};
const FORECAST: Forecast = {
  departure: "2027-07-03T08:30:00Z",
  back: "2027-07-03T13:45:00Z",
  outlook: "dry",
  over: [],
  is_old: false,
  has_gaps: false,
  is_beyond: false,
  fetched: "2027-07-03T06:00:00Z",
  top_height: 1948,
  top_temperature: 11.2,
  parts: [PART, { ...PART, from_metres: 100_000, to_metres: 200_000 }],
  rank: [0, 0, 0, 0],
  wet: null,
  sunset: null,
  sunrise: null,
};
const LOOP: Loop = {
  id: "klausen",
  name: "Klausen",
  description: "Over the Klausen.",
  draft: false,
  metres: 200_000,
  riding_seconds: 4.5 * 3600,
  break_seconds: 45 * 60,
  passes: [{ name: "Klausen", status: "unknown", source: null, date: null, expires: null }],
  unknown_heights: [],
  possible_closures: [],
  disruptions: [],
  closed_road: null,
  waypoints: [
    { name: "Einsiedeln", lon: 8.75, lat: 47.13 },
    { name: "Klausen", lon: 8.85, lat: 46.87 },
  ],
  forecast: FORECAST,
  places: [],
  fuel: null,
  line: [
    [8.54, 47.38],
    [8.85, 46.87],
    [8.54, 47.38],
  ],
};
const FOUND: Suggestions = {
  loops: [LOOP],
  shortest: null,
  closed: [],
  unknown: [],
  avoids_unknown: false,
  available: 1,
  closures_checked: "2027-07-03T06:00:00Z",
};
const MADE: Loop = {
  ...LOOP,
  id: "generated-1",
  name: "Round trip over Ricken",
  passes: [
    {
      name: "Ricken",
      status: "open",
      source: "https://x.ch/r",
      date: "2027-07-01",
      expires: "2027-08-01",
    },
  ],
  waypoints: [
    { name: "", lon: 8.75, lat: 47.13 },
    { name: "Ricken", lon: 9.0, lat: 47.25 },
  ],
};
const INCLUDE = "Include unknown passes";
const NONE: Suggestions = { ...FOUND, loops: [], available: 0 };
const PLACES = {
  results: [
    {
      attrs: {
        origin: "gazetteer",
        objectclass: "TLM_SIEDLUNGSNAME",
        label: "<b>Zürich\n</b> (ZH) - Dübendorf,Zollikon",
        lon: 8.54,
        lat: 47.38,
      },
    },
    {
      attrs: {
        origin: "gazetteer",
        objectclass: "TLM_NUTZUNGSAREAL",
        label: "<b>Primarschule Zürich</b>",
        lon: 8.5,
        lat: 47.3,
      },
    },
  ],
};
const PROFILE = [
  { dist: 0, alts: { COMB: 408.2 } },
  { dist: 200_000, alts: { COMB: 1948 } },
];

const text = (element: Element) => element.textContent.replace(/\s+/g, " ");

let answers: Record<string, (body: string, url: string) => Response | Promise<Response>>;
let asked: { url: string; body: string }[];
let isDesktop: boolean;
let comeClose: (() => void)[]; // One for each small map

beforeEach(() => {
  // jsdom has none of these.
  Element.prototype.scrollIntoView = () => {};
  Element.prototype.animate = () => ({ cancel() {} }) as never;
  Element.prototype.getAnimations = () => [];
  localStorage.clear();
  localStorage.setItem("dryline-view", '"full"');
  window.applyTheme = () => {};
  // jsdom has no layout.
  window.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
  comeClose = [];
  window.IntersectionObserver = class {
    constructor(seen: IntersectionObserverCallback) {
      comeClose.push(() => seen([{ isIntersecting: true } as never], this as never));
    }
    observe() {}
    disconnect() {}
  } as never;
  isDesktop = true;
  window.matchMedia = (query) =>
    Object.assign(new EventTarget(), {
      matches: isDesktop && query.includes("width >= 60rem"),
    }) as unknown as MediaQueryList;
  // jsdom has no dialogs.
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function () {
    this.open = false;
  };
  asked = [];
  answers = {
    SearchServer: () => Response.json(PLACES),
    "/api/suggestions": () => Response.json(FOUND),
    "/api/generated": () => Response.json(NONE),
    "profile.json": () => Response.json(PROFILE),
    "/api/host": () => Response.json({ legal_url: null }),
  };
  vi.stubGlobal("fetch", async (url: string, options?: RequestInit) => {
    if (url !== "/api/host") asked.push({ url, body: String(options?.body) }); // Asked at the start.
    const name = Object.keys(answers).find((part) => url.includes(part))!;
    return answers[name]!(String(options?.body), url);
  });
});

afterEach(() => {
  location.hash = "";
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

/** The value under a name above the chart. */
const cell = (name: string) =>
  text(screen.getByText(name, { selector: "dt" }).nextElementSibling!).trim();

async function chooseZurich() {
  const start = screen.getByRole("combobox", { name: "Start" });
  await fireEvent.input(start, { target: { value: "Zürich" } });
  await fireEvent.click(await screen.findByRole("option", { name: "Zürich (ZH)" }));
}

async function findLoops() {
  render(App);
  await chooseZurich();
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
}

/** The four of an open ride. */
const numbers = () =>
  [...document.querySelectorAll(".facts dl > div")].map((one) => text(one).trim());

/** Opens the ride that is on the map. */
async function openLoop() {
  await fireEvent.click(await screen.findByRole("button", { name: /Details/, current: true }));
}

test("FR1, FR3: sends the ride details and lists the loops that fit", async () => {
  vi.useFakeTimers({ toFake: ["Date"], now: Date.parse("2026-12-28T10:10+01:00") });
  await findLoops();
  expect(await screen.findByRole("heading", { name: "One ride fits your day" })).toBeTruthy();
  const { body } = asked.find(({ url }) => url === "/api/suggestions")!;
  expect(JSON.parse(body)).toMatchObject({
    start: { lon: 8.54, lat: 47.38 },
    leave: "11:00",
    back: "16:30",
    max_riding_minutes: 360,
    break_minutes: null,
  });
  const loop = screen.getByRole("button", { name: /Klausen/, current: true });
  expect(text(loop)).toContain("4 h 30 min riding, 200 km");
  expect(text(loop)).toContain("10:30 – to around 15:45"); // The dash is only for the eye.
  await fireEvent.click(loop);
  const { textContent } = document.body;
  expect(numbers()).toEqual([
    "Best start 10:30",
    "Back around 15:45",
    "Riding 4 h 30 min",
    "Distance 200 km",
  ]);
  expect(textContent).toContain("With 45 min of breaks.");
});

test("FR59: a ride says what to take, and that it is only a suggestion", async () => {
  await findLoops();
  await openLoop();
  expect(await screen.findByRole("heading", { name: "Take with you" })).toBeTruthy();
  expect(document.body.textContent).toMatch(/Only a suggestion.*full protective gear/s);
});

test("FR18, QR18: a ride starts with its numbers and all warnings, dangers first", async () => {
  const icy = { ...FORECAST, parts: [{ ...PART, ice: true, temperature: 1 }] };
  answers["/api/suggestions"] = () =>
    Response.json({ ...FOUND, loops: [{ ...LOOP, forecast: icy }], closures_checked: null });
  isDesktop = false;
  await findLoops();
  await openLoop();
  const order = [
    screen.getByText("Best start"),
    screen.getByText("Ice possible."),
    screen.getByText("Pass status unknown."),
    screen.getByText("No list of closed roads."),
    screen.getByRole("button", { name: "Navigate" }),
    screen.getByRole("heading", { name: "Take with you" }),
    // Always in sight on a phone, so last for the keyboard.
    screen.getByRole("button", { name: "Map & weather" }),
    screen.getByRole("button", { name: "Share" }),
  ];
  for (const [i, one] of order.slice(1).entries())
    expect(isAfter(one, order[i]!), String(i)).toBe(true);
  expect(cell("Arrival")).toBe("latest 12:30"); // Not when the rider is probably back (FR12)
});

const NOON = Date.parse("2027-07-03T10:00Z"); // 12:00 in Switzerland
const DAYS = ["03", "04", "05", "06", "07"].map((day) => `2027-07-${day}`);
const bar = () => within(screen.getByRole("group", { name: /best of these rides/ }));
const cells = () => bar().getAllByRole<HTMLButtonElement>("button").map(text);

/** The search is for Saturday 3 July, with one loop picked by hand and one made. */
async function findOnSaturday(date = DAYS[0]!, madeDays: DayOutlook[] | null = null) {
  vi.useFakeTimers({ toFake: ["Date"], now: NOON });
  answers["/api/generated"] = () => Response.json({ ...FOUND, loops: [MADE], best_days: madeDays });
  render(App);
  await chooseZurich();
  await fireEvent.input(screen.getByLabelText("Date"), { target: { value: date } });
  await fireEvent.input(screen.getByLabelText("Leave at"), { target: { value: "13:00" } });
  await fireEvent.input(screen.getByLabelText("Back by"), { target: { value: "20:00" } });
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  await screen.findByRole("heading", { name: "2 rides fit your day" });
}

const onDay = (date: string, changes: Partial<DayOutlook> = {}): DayOutlook => ({
  ...noOutlook(date),
  outlook: "dry",
  checked: new Date(NOON).toISOString(),
  rank: [0, 0, 0, 0],
  ...changes,
});

test("FR56: the bar rates the next 5 days, and a tap shows the same rides on that day", async () => {
  // The better of the loop picked by hand and the one made by Dryline
  const rainy = (day: number, rank: number[]) =>
    onDay(DAYS[day]!, { outlook: "over", over: ["rain"], rank });
  const best_days = [
    rainy(1, [2, 3, 0, 0]),
    onDay(DAYS[2]!, { warnings: ["ice"] }),
    rainy(3, [2, 1, 0, 0]),
  ];
  answers["/api/suggestions"] = () => Response.json({ ...FOUND, best_days });
  await findOnSaturday(DAYS[0], [
    onDay(DAYS[1]!),
    onDay(DAYS[2]!, { is_closed: true }),
    onDay(DAYS[4]!, { outlook: "unknown", rank: [1, 0, 0, 0] }),
  ]);
  await vi.waitFor(() => expect(cells()[1]).toBe("Sun 4 Dry"));
  expect(cells()).toEqual([
    "Sat 3 No ride",
    "Sun 4 Dry",
    "Mon 5 Danger: Ice possible",
    "Tue 6 Rain",
    "Wed 7 Unknown",
  ]);
  expect(sent("/api/suggestions")[0].days).toEqual(DAYS);
  expect(sent("/api/generated")[0].days).toEqual(DAYS);
  expect(sent("/api/days")).toEqual([]);

  // The one made by Dryline is better on Monday. The other one is closed.
  const closed = LOOP.passes.map((pass) => ({ ...pass, status: "closed" as const }));
  const plain = { name: "Your ride", description: "", waypoints: [] };
  answers["/api/day"] = () =>
    Response.json({
      ...FOUND,
      loops: [
        { ...MADE, ...plain, id: "1", isGenerated: undefined },
        { ...LOOP, ...plain, id: "0", passes: closed },
      ],
    });
  await fireEvent.click(bar().getByRole("button", { name: /Mon 5/ }));
  await vi.waitFor(() =>
    expect(bar().getByRole("button", { pressed: true }).textContent).toContain("Mon 5"),
  );
  const [asked] = sent("/api/day");
  const rules = { max_riding_minutes: 360, include_unknown: false };
  expect(asked).toMatchObject({ date: DAYS[2], ...rules });
  expect(asked.rides).toHaveLength(2);
  expect(asked.rides[0][0]).toEqual({ lon: 8.54, lat: 47.38 });
  const [first, second] = screen.getAllByRole("button", { name: /Details/ });
  expect(text(first!)).toContain("Round trip over Ricken");
  expect(text(first!)).toContain("Made by Dryline.");
  expect(text(second!)).toContain("Klausen");
  expect(text(second!)).toContain("Picked by hand");
  expect(text(second!)).toContain("Danger: Closed: Klausen");
  await fireEvent.click(screen.getByRole("button", { name: "Change" }));
  expect(screen.getByLabelText<HTMLInputElement>("Date").value).toBe(DAYS[2]);
});

test("FR56, QR18: without an answer the days are unknown, and the list stays as it was", async () => {
  await findOnSaturday();
  await vi.waitFor(() => expect(cells()[0]).toBe("Sat 3 Unknown"));
  expect(cells()[4]).toBe("Wed 7 Unknown");
  answers["/api/day"] = () => Response.json({ detail: "Not now." }, { status: 503 });
  await fireEvent.click(bar().getByRole("button", { name: /Mon 5/ }));
  expect((await screen.findByRole("alert")).textContent).toBe("Not now.");
  expect(bar().getByRole("button", { pressed: true }).textContent).toContain("Sat 3");
  expect(screen.getAllByRole("button", { name: /Details/ })).toHaveLength(2);
});

test("FR61, FR56: a tap on another day also shows the passes with a ban on that day", async () => {
  await findOnSaturday();
  expect(screen.queryByText(/^Closed on this day/)).toBeNull();
  const passes_closed = [{ ...BANNED, ban: BAN }];
  const loops = [{ ...MADE, id: "1" }];
  answers["/api/day"] = () => Response.json({ ...FOUND, loops, passes_closed });
  await fireEvent.click(bar().getByRole("button", { name: /Sun 4/ }));
  const box = (await screen.findByText(/^Closed on this day/)).closest(".warning")!;
  expect(text(box)).toContain("Weissenstein: on Sundays");
});

test("FR56: the days of the first loops stay if no others can be made", async () => {
  vi.useFakeTimers({ toFake: ["Date"], now: NOON });
  const best_days = [onDay(DAYS[0]!), onDay(DAYS[1]!, { checked: "2027-07-03T06:00Z" })];
  answers["/api/suggestions"] = () => Response.json({ ...FOUND, best_days });
  answers["/api/generated"] = () => Response.json({ detail: "Not now." }, { status: 503 });
  render(App);
  await chooseZurich();
  await fireEvent.input(screen.getByLabelText("Date"), { target: { value: DAYS[0] } });
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  // The second one is old by now (QR18).
  await vi.waitFor(() =>
    expect(cells().slice(0, 3)).toEqual(["Sat 3 Dry", "Sun 4 Unknown", "Mon 5 No ride"]),
  );
});

test("FR56, FR22: a tap on the shown day doesn't stop a new search", async () => {
  const unknown = [{ name: "Susten", passes: ["Susten"] }];
  answers["/api/suggestions"] = () => Response.json({ ...FOUND, unknown });
  await findOnSaturday(
    DAYS[0],
    DAYS.map((date) => onDay(date)),
  );
  let answer!: (response: Response) => void;
  answers["/api/suggestions"] = () => new Promise((resolve) => (answer = resolve));
  await fireEvent.click(screen.getByRole("button", { name: INCLUDE }));
  await fireEvent.click(bar().getByRole("button", { name: /Sat 3/ }));
  answers["/api/generated"] = () => Response.json({ ...FOUND, loops: [] });
  answer(Response.json({ ...FOUND, loops: [{ ...LOOP, name: "Susten" }] }));
  expect(await screen.findByRole("button", { name: /Susten/ })).toBeTruthy();
});

test("FR56: on another day, the list says how many of its own rides Dryline made", async () => {
  await findOnSaturday(
    DAYS[0],
    DAYS.map((date) => onDay(date)),
  );
  expect(document.body.textContent).toContain("Dryline made 1 of them");
  answers["/api/day"] = () => Response.json({ ...FOUND, loops: [{ ...LOOP, id: "0" }] });
  await fireEvent.click(bar().getByRole("button", { name: /Mon 5/ }));
  await screen.findByRole("heading", { name: "One ride fits your day" });
  expect(document.body.textContent).not.toContain("Dryline made");
  expect(screen.getByRole("button", { name: "Show 5 more" })).toBeTruthy();
});

test("FR56: beyond the forecast, the app says when to check again", async () => {
  answers["/api/days"] = () => Response.json(DAYS.map((date) => onDay(date)));
  answers["/api/day"] = () => Response.json({ ...FOUND, loops: [{ ...LOOP, id: "0" }] });
  await findOnSaturday("2027-07-17");
  expect(document.body.textContent).toMatch(/Sat 17 July:\s+no forecast before 13 July\./);
  expect(sent("/api/suggestions")[0].days).toEqual([]);
  expect(sent("/api/generated")[0].days).toEqual([]);
  await fireEvent.click(await screen.findByRole("button", { name: "Show the next 5 days" }));
  await vi.waitFor(() => expect(document.activeElement?.id).toBe(`day-${DAYS[0]}`));
  expect(cells()[0]).toBe("Sat 3 Dry");
  expect(await screen.findByRole("heading", { name: "One ride fits your day" })).toBeTruthy();
  // On another day, both are compared again.
  await fireEvent.click(bar().getByRole("button", { name: /Sun 4/ }));
  await vi.waitFor(() => expect(sent("/api/day")).toHaveLength(2));
  expect(sent("/api/day")[1].rides).toHaveLength(2);
});

test("QR6: what was left out stays while the next search runs, so nothing jumps", async () => {
  const closed = [{ name: "Susten", passes: [], road_updated: "2027-07-02" }];
  const unknown = [{ name: "B", passes: ["B"] }];
  answers["/api/generated"] = () => Response.json(NONE);
  answers["/api/suggestions"] = () => Response.json({ ...NONE, closed, unknown });
  await findLoops();
  const button = await screen.findByRole("button", { name: INCLUDE });
  await screen.findByText(/Left out: Susten/);
  answers["/api/suggestions"] = () => new Promise(() => {});
  await fireEvent.click(button);
  await vi.waitFor(() => expect(sent("/api/suggestions")).toHaveLength(2));
  expect(document.body.textContent).toContain("Left out: Susten");
});

test("FR56, FR22: what is left out belongs to its day", async () => {
  const closed = [{ name: "Susten", passes: [], road_updated: "2027-07-02" }];
  const best_days = DAYS.map((date) => onDay(date));
  answers["/api/generated"] = () => Response.json(NONE);
  answers["/api/suggestions"] = () => Response.json({ ...NONE, closed });
  await findLoops();
  await screen.findByText(/found no good round trip/);
  expect(document.body.textContent).toContain("Left out: Susten");
  cleanup();
  // With a ride, the map marks the closed passes instead (FR21).
  answers["/api/suggestions"] = () => Response.json({ ...FOUND, closed, best_days });
  await findOnSaturday();
  expect(document.body.textContent).not.toContain("Left out: Susten");
  const unknown = [{ name: "Your ride", passes: ["Ricken"] }];
  answers["/api/day"] = () => Response.json({ ...FOUND, loops: [{ ...LOOP, id: "0" }], unknown });
  await fireEvent.click(bar().getByRole("button", { name: /Mon 5/ }));
  await screen.findByRole("heading", { name: "One ride fits your day" });
  expect(document.body.textContent).not.toContain("Left out: Susten");
  expect(document.body.textContent).toContain("Some rides are left out");
  answers["/api/day"] = () =>
    Response.json({ ...FOUND, loops: [LOOP, MADE].map((one, i) => ({ ...one, id: `${i}` })) });
  await fireEvent.click(bar().getByRole("button", { name: /Sat 3/ }));
  await screen.findByRole("heading", { name: "2 rides fit your day" });
  expect(document.body.textContent).not.toContain("Pass status unknown");
});

test("FR56: while a day loads, no more rides are made, and the shown day keeps the list", async () => {
  await findOnSaturday(
    DAYS[0],
    DAYS.map((date) => onDay(date)),
  );
  let answer!: (response: Response) => void;
  answers["/api/day"] = () => new Promise((resolve) => (answer = resolve));
  const more = screen.getByRole("button", { name: "Show 5 more" });
  expect(more.getAttribute("aria-disabled")).toBe("false");
  await fireEvent.click(bar().getByRole("button", { name: /Mon 5/ }));
  await vi.waitFor(() => expect(more.getAttribute("aria-disabled")).toBe("true"));
  const before = sent("/api/generated").length;
  await fireEvent.click(more);
  expect(sent("/api/generated")).toHaveLength(before);

  await fireEvent.click(bar().getByRole("button", { name: /Sat 3/ }));
  expect(more.getAttribute("aria-disabled")).toBe("false");
  answer(Response.json({ ...FOUND, loops: [{ ...LOOP, id: "0" }] }));
  await new Promise((resolve) => setTimeout(resolve));
  expect(bar().getByRole("button", { pressed: true }).textContent).toContain("Sat 3");
  expect(screen.getAllByRole("button", { name: /Details/ })).toHaveLength(2);

  // More loops can only make a day better.
  const best_days = [
    onDay(DAYS[1]!, { outlook: "over", over: ["cold"], rank: [2, 0, 0, 0] }),
    onDay(DAYS[2]!, { outlook: "within", rank: [0, -1, 0, 0] }),
  ];
  answers["/api/generated"] = () =>
    Response.json({ ...FOUND, loops: [{ ...MADE, id: "more" }], best_days });
  await fireEvent.click(more);
  await screen.findByRole("heading", { name: "3 rides fit your day" });
  expect(cells().slice(0, 3)).toEqual(["Sat 3 Dry", "Sun 4 Dry", "Mon 5 Within limits"]);
});

test("QR6, FR56: a tapped day is marked until its rides are there, or can't be", async () => {
  await findOnSaturday(
    DAYS[0],
    DAYS.map((date) => onDay(date)),
  );
  let answer!: (response: Response) => void;
  answers["/api/day"] = () => new Promise((resolve) => (answer = resolve));
  const day = (name: RegExp) => bar().getByRole("button", { name });
  const marked = () =>
    cells().filter((_, i) => bar().getAllByRole("button")[i]!.querySelector(".loading"));
  const chosen = () => text(bar().getByRole("button", { pressed: true }));
  expect(marked()).toEqual([]);

  await fireEvent.click(day(/Mon 5/));
  expect(marked()).toEqual(["Mon 5 Dry"]);
  expect(chosen()).toBe("Sat 3 Dry"); // The rides on the screen are still for it.
  expect(screen.getByText("Looking at Mon 5…").getAttribute("role")).toBe("status");
  await fireEvent.click(day(/Sat 3/)); // Back
  expect(marked()).toEqual([]);
  expect(screen.queryByText(/^Looking at/)).toBeNull();

  await fireEvent.click(day(/Sun 4/));
  await fireEvent.click(day(/Mon 5/)); // Another one, while the first is on its way
  expect(marked()).toEqual(["Mon 5 Dry"]);
  answer(Response.json({ detail: "Not now." }, { status: 503 }));
  expect((await screen.findByRole("alert")).textContent).toContain("Not now.");
  expect(marked()).toEqual([]);
  expect(chosen()).toBe("Sat 3 Dry");

  await fireEvent.click(day(/Mon 5/));
  answer(Response.json({ ...FOUND, loops: [{ ...LOOP, id: "0" }] }));
  await vi.waitFor(() => expect(chosen()).toBe("Mon 5 Dry"));
  expect(marked()).toEqual([]);
});

test("QR6: a new screen comes from the side it is on, but not when the page opens", async () => {
  isDesktop = false;
  const sides: string[] = [];
  const watcher = new MutationObserver((all) => {
    for (const { oldValue, target } of all) {
      const side = oldValue?.match(/from-(left|right)/)?.[1];
      if (side) sides.push(`${(target as Element).classList[0]} ${side}`);
    }
  });
  watcher.observe(document.body, {
    subtree: true,
    attributeOldValue: true,
    attributeFilter: ["class"],
  });
  const press = async (name: string | RegExp) => {
    sides.length = 0;
    await fireEvent.click(screen.getAllByRole("button", { name })[0]!);
    await tick();
    return sides.join();
  };
  try {
    await findLoops();
    await screen.findByRole("heading", { name: /fits your day/ });
    expect(sides).toEqual(["panel right"]); // The list, but not the form that was there first
    expect(await press(/Details/)).toBe("panel right");
    expect(await press("Edit waypoints")).toBe("panel right");
    expect(await press("Your passport")).toBe("panel right");
    expect(await press("Back")).toBe("panel left");
    expect(await press(/^All/)).toBe("panel left");
    expect(await press("Change")).toBe("panel left");
    sides.length = 0;
    location.hash = new URL(toLink(LINK, "https://x.ch/")).hash; // Also in the list of saved rides
    await fireEvent(window, new HashChangeEvent("hashchange"));
    expect(sides).toEqual(["panel right"]);
    expect(await press("Plan your own ride")).toBe("panel left");
  } finally {
    location.hash = "";
    watcher.disconnect();
  }
});

test("FR57, QR19: a surprise is one good ride, with another one, and the form as it was", async () => {
  const third = { ...MADE, id: "third", name: "Third" };
  const icy = { ...FORECAST, parts: [{ ...PART, ice: true }] };
  vi.useFakeTimers({ toFake: ["Date"], now: Date.parse(FORECAST.fetched!) });
  answers["/api/generated"] = () =>
    Response.json({ ...FOUND, loops: [MADE, { ...third, forecast: icy }] });
  render(App);
  await chooseZurich();
  await fireEvent.click(screen.getByRole("button", { name: "Surprise me" }));
  const names = [LOOP.name, MADE.name];
  const seen: string[] = [];
  for (let i = 0; i < 4; i++) {
    const title = await vi.waitFor(() => {
      const found = document.activeElement!;
      expect(found.id).toBe("loop-title");
      expect(found.textContent).not.toBe(seen.at(-1));
      return found.textContent;
    });
    seen.push(title);
    expect(screen.queryByRole("button", { name: /^All/ })).toBeNull();
    // The panel would share the ride before (QR19).
    expect(screen.queryByRole("heading", { name: "Share this ride" })).toBeNull();
    await fireEvent.click(screen.getByRole("button", { name: "Share" }));
    expect(screen.getByRole("heading", { name: "Share this ride" })).toBeTruthy();
    await fireEvent.click(screen.getByRole("button", { name: "Another one" }));
  }
  expect([...new Set(seen)].sort()).toEqual(names.sort());
  expect(sent("/api/suggestions")).toHaveLength(1);
  await fireEvent.click(screen.getByRole("button", { name: "Back to the form" }));
  expect(screen.getByRole<HTMLInputElement>("combobox", { name: "Start" }).value).toContain(
    "Zürich",
  );
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  expect(await screen.findByRole("heading", { name: "3 rides fit your day" })).toBeTruthy();
});

test("FR57: without a good ride, the app says so and shows the list", async () => {
  withForecast({ outlook: "over", over: ["rain"] }, { rain: 3 });
  render(App);
  await chooseZurich();
  await fireEvent.click(screen.getByRole("button", { name: "Surprise me" }));
  const title = await screen.findByRole("heading", { name: "One ride fits your day" });
  expect(document.body.textContent).toContain("No surprise this time");
  await vi.waitFor(() => expect(document.activeElement).toBe(title));
});

test("FR57, QR18: a forecast that got old is no surprise, and the list says so", async () => {
  vi.useFakeTimers({ toFake: ["Date"], now: Date.parse(FORECAST.fetched!) });
  answers["/api/generated"] = () => Response.json({ ...FOUND, loops: [MADE] });
  render(App);
  await chooseZurich();
  await fireEvent.click(screen.getByRole("button", { name: "Surprise me" }));
  const another = await screen.findByRole("button", { name: "Another one" });
  vi.setSystemTime(Date.now() + 210 * 60_000); // Before the page looks at the clock again
  await fireEvent.click(another);
  const title = await screen.findByRole("heading", { name: "2 rides fit your day" });
  await vi.waitFor(() => expect(document.activeElement).toBe(title));
  expect(document.body.textContent).toContain("No other surprise this time");
  answers["/api/generated"] = () => Response.json({ ...FOUND, loops: [] });
  await fireEvent.click(screen.getByRole("button", { name: "Show 5 more" }));
  expect(document.body.textContent).not.toContain("No other surprise");
});

test("FR57, QR9: a surprise says that some loops are missing, and a refused one keeps its button", async () => {
  answers["/api/generated"] = () => Response.json({ detail: "Not now." }, { status: 503 });
  render(App);
  await chooseZurich();
  const refused = Response.json({ detail: "Too far." }, { status: 422 });
  const works = answers["/api/suggestions"]!;
  answers["/api/suggestions"] = () => refused;
  await fireEvent.click(screen.getByRole("button", { name: "Surprise me" }));
  await vi.waitFor(() => expect(document.activeElement?.id).toBe("surprise"));
  answers["/api/suggestions"] = works;
  await fireEvent.click(screen.getByRole("button", { name: "Surprise me" }));
  await vi.waitFor(() => expect(document.activeElement?.id).toBe("loop-title"));
  expect(screen.getByRole("button", { name: "Back to the form" })).toBeTruthy();
  expect(document.body.textContent).toContain("Some rides couldn't be loaded");
});

test("FR57: whoever leaves while the surprise is on its way doesn't get it", async () => {
  let arrive = (_: Response) => {};
  answers["/api/generated"] = () => new Promise<Response>((done) => (arrive = done));
  render(App);
  await chooseZurich();
  await fireEvent.click(screen.getByRole("button", { name: "Surprise me" }));
  await screen.findByRole("heading", { name: "Looking for your ride…" });
  expect(screen.queryByText("Klausen")).toBeNull();
  await fireEvent.click(screen.getByRole("button", { name: "Back to the form" }));
  arrive(Response.json({ ...FOUND, loops: [MADE] }));
  await tick();
  await tick();
  expect(screen.queryByRole("button", { name: "Another one" })).toBeNull();
  expect(screen.getByRole("button", { name: "Surprise me" })).toBeTruthy();
});

test("QR6, QR19: the list names the dangers of each ride, and a ride opens on its own", async () => {
  const icy: Forecast = { ...FORECAST, parts: [{ ...PART, ice: true, temperature: 1 }] };
  answers["/api/suggestions"] = () =>
    Response.json({ ...FOUND, loops: [LOOP, { ...MADE, forecast: icy }] });
  await findLoops();
  await screen.findByRole("heading", { name: "2 rides fit your day" });
  const two = LOOP.passes.map((pass) => ({ ...pass, status: "unknown" as const }));
  expect(brief({ ...LOOP, passes: [...two, ...two] })).toEqual([
    { title: "Pass status unknown", name: "2 unknown passes" },
  ]);
  const [klausen, ricken] = screen.getAllByRole("button", { name: /Details/ });
  expect(text(klausen!)).toContain("Unknown pass: Klausen");
  expect(text(klausen!)).not.toContain("Ice possible");
  expect(text(ricken!)).toContain("Danger: Ice possible"); // Screen readers can't see the shape.
  expect(text(klausen!)).not.toContain("Danger:");
  expect(screen.queryByRole("button", { name: "Share" })).toBeNull();

  await fireEvent.click(ricken!);
  const title = await screen.findByRole("heading", { name: "Round trip over Ricken" });
  expect(document.activeElement).toBe(title);
  expect(document.body.textContent).toMatch(/Ice possible\.\s+Down to 1 °C/);
  expect(screen.getByRole("button", { name: "Share" }).className).toContain("primary");
  await fireEvent.click(screen.getByRole("button", { name: "All 2 rides" }));
  expect(document.activeElement).toBe(
    screen.getByRole("button", { name: /Ricken/, current: true }),
  );
});

test("FR1: shows the default for breaks", async () => {
  render(App);
  // In the full view, only in the closed row, which the simple view doesn't have
  expect(screen.getByText("breaks every 1.5 h, no rain")).toBeTruthy();
  expect(screen.queryByText("Breaks: 15 min every 1.5 h")).toBeNull();
  expect(screen.getByRole("option", { name: "15 min every 1.5 h" })).toBeTruthy();
  await fireEvent.click(screen.getByRole("button", { name: "Fewer options" }));
  expect(screen.getByText("Breaks: 15 min every 1.5 h")).toBeTruthy();
});

test("QR18: names every pass that isn't known to be open", async () => {
  await findLoops();
  await openLoop();
  const warning = (await screen.findByText("Pass status unknown.")).closest("p")!;
  expect(warning.textContent).toContain("Klausen");
});

test("a draft is labelled", async () => {
  answers["/api/suggestions"] = () =>
    Response.json({ ...FOUND, loops: [{ ...LOOP, draft: true }] });
  await findLoops();
  expect(await screen.findByText("Draft")).toBeTruthy();
});

test("says that there are no loops picked by hand yet", async () => {
  answers["/api/suggestions"] = () => Response.json(NONE);
  await findLoops();
  expect(await screen.findByRole("heading", { name: "No ride fits your day" })).toBeTruthy();
  expect(screen.getByText(/none has been published so far/)).toBeTruthy();
  expect(screen.getByText(/found no good round trip/)).toBeTruthy();
});

test("FR2, QR2: loops made for the ride join the others later, the best weather first", async () => {
  let arrive = () => {};
  const rainy = [{ ...PART, rain: 0.4 }];
  const wet: Forecast = {
    ...FORECAST,
    outlook: "over",
    over: ["rain"],
    rank: [2, 0, 0, 0.4],
    parts: rainy,
  };
  answers["/api/suggestions"] = () =>
    Response.json({ ...FOUND, loops: [{ ...LOOP, forecast: wet }] });
  answers["/api/generated"] = () =>
    new Promise((done) => {
      arrive = () => done(Response.json({ ...FOUND, loops: [MADE] }));
    });
  await findLoops();
  await screen.findByRole("heading", { name: "One ride fits your day" });
  expect(screen.getByText("Looking for more rides…")).toBeTruthy();
  arrive();
  await screen.findByRole("heading", { name: "2 rides fit your day" });
  expect(screen.getByText(/Dryline made 1 of them/)).toBeTruthy();
  const loops = screen.getAllByRole("button", { name: /riding/ });
  expect(loops.map((loop) => loop.getAttribute("aria-current"))).toEqual(["false", "true"]);
  expect(text(loops[0]!)).toContain("Round trip over Ricken");
  const stops = LOOP.waypoints.map(({ lon, lat }) => ({ lon, lat }));
  const curated = { name: LOOP.name, is_picked: true, stops };
  expect(sent("/api/generated")).toEqual([
    { ...sent("/api/suggestions")[0], shown: [curated], in_parts: true },
  ]);
});

/** An answer whose lines arrive when the test wants. */
function inParts() {
  let to!: ReadableStreamDefaultController<Uint8Array>;
  const body = new ReadableStream<Uint8Array>({ start: (controller) => void (to = controller) });
  answers["/api/generated"] = () => new Response(body);
  return {
    send: (part: object) =>
      to.enqueue(new TextEncoder().encode(JSON.stringify({ ...FOUND, ...part }) + "\n")),
    end: () => to.close(),
    fail: () => to.error(new TypeError("network error")),
  };
}
const LATER: Loop = { ...MADE, id: "back-1", name: "Loop from later" };
const cards = () => [...document.querySelectorAll("[id^=open-]")];
const titles = () => cards().map((card) => text(card.querySelector(".heading-sm")!));

test("FR2, FR14: the first loops come early, and the others below them", async () => {
  const parts = inParts();
  await findLoops();
  await screen.findByText("Looking for more rides…");
  const places = [...document.querySelectorAll(".holder")];
  parts.send({ loops: [MADE], has_more: true });
  await screen.findByText("1 so far. Looking for more rides…");
  const before = titles();
  expect(before).toHaveLength(2);
  // The new one takes the place of the first placeholder. The others stay.
  const left = [...document.querySelectorAll(".holder")];
  expect(left).toHaveLength(4);
  expect(left.every((one, i) => one === places[i + 1])).toBe(true);
  expect(screen.queryByRole("button", { name: "Show 5 more" })).toBeNull();
  const chosen = () => cards().map((card) => card.getAttribute("aria-current"));
  const selected = chosen();

  // It has the best weather, but doesn't move the others.
  parts.send({ loops: [{ ...LATER, forecast: { ...FORECAST, rank: [-9, 0, 0, 0] } }] });
  parts.end();
  await screen.findByText(/The last one came later, marked “New”\./);
  expect(titles().slice(0, 2)).toEqual(before);
  expect(titles()[2]).toContain("Loop from later");
  expect(chosen().slice(0, 2)).toEqual(selected);
  expect(screen.getByText(/Newest last\./)).toBeTruthy();
  expect(screen.getAllByText("New")).toHaveLength(1);
  expect(document.querySelector(".holder")).toBeNull();
  expect(screen.getByRole("button", { name: "Show 5 more" })).toBeTruthy();
});

test.each(["end", "fail"] as const)(
  "QR9, FR56: the first loops stay if the others don't arrive (%s)",
  async (how) => {
    vi.useFakeTimers({ toFake: ["Date"], now: NOON });
    const best_days = [onDay(DAYS[0]!)];
    answers["/api/suggestions"] = () => Response.json({ ...FOUND, best_days });
    const parts = inParts();
    render(App);
    await chooseZurich();
    await fireEvent.input(screen.getByLabelText("Date"), { target: { value: DAYS[0] } });
    await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
    parts.send({ loops: [MADE], has_more: true });
    await screen.findByText(/so far/);
    parts[how]();
    const problem = await screen.findByRole("alert");
    expect(text(problem)).toContain("Dryline couldn't make more rides for your start and times.");
    expect(titles()).toHaveLength(2);
    // Nobody has compared the days of the first ones, so "No ride" would be wrong.
    expect(cells().slice(0, 2)).toEqual(["Sat 3 Dry", "Sun 4 Unknown"]);
    // Below them, so that they keep their place
    const last = cards().at(-1)!;
    expect(last.compareDocumentPosition(problem) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByRole("button", { name: "Show 5 more" })).toBeTruthy();
  },
);

test("FR2: a new search halfway stops the one before", async () => {
  const parts = inParts();
  await findLoops();
  parts.send({ loops: [MADE], has_more: true });
  await screen.findByText(/so far/);
  answers["/api/generated"] = () => Response.json({ ...FOUND, loops: [] });
  await fireEvent.click(screen.getByRole("button", { name: "Change" }));
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  await screen.findByText("Dryline found no more rides.");
  parts.send({ loops: [LATER] });
  parts.end();
  await new Promise((done) => setTimeout(done, 50));
  expect(screen.queryByText(/Loop from later/)).toBeNull();
  expect(titles()).toHaveLength(1);
});

test("FR2: the rider can ask for more rides until there are no more", async () => {
  const further = [2, 3].map((i) => ({ ...MADE, id: `generated-1-${i}`, name: `Loop ${i}` }));
  answers["/api/suggestions"] = () => Response.json(NONE);
  answers["/api/generated"] = () => Response.json({ ...FOUND, loops: [MADE] });
  await findLoops();
  const more = await screen.findByRole("button", { name: "Show 5 more" });
  expect(screen.queryByText("New")).toBeNull();

  answers["/api/generated"] = () => Response.json({}, { status: 500 });
  await fireEvent.click(more);
  await screen.findByText(/couldn't make more rides/);
  expect(screen.getByRole("heading", { name: "One ride fits your day" })).toBeTruthy();

  answers["/api/generated"] = () => Response.json({ ...FOUND, loops: further });
  await fireEvent.click(more);
  await screen.findByRole("heading", { name: "3 rides fit your day" });
  expect(screen.getByText(/2 more rides are at the end of the list/)).toBeTruthy();
  expect(screen.getAllByText("New")).toHaveLength(2);
  expect(screen.getByRole("button", { name: /Ricken/, current: true })).toBeTruthy();

  answers["/api/generated"] = () => Response.json(NONE);
  await fireEvent.click(more);
  const none = await screen.findByText(/found no more rides/);
  await vi.waitFor(() => expect(document.activeElement).toBe(none));
  expect(screen.queryByRole("button", { name: "Show 5 more" })).toBeNull();
  expect(screen.getByRole("heading", { name: "3 rides fit your day" })).toBeTruthy();
  const shown = sent("/api/generated").map((asked) => asked.shown.length);
  expect(shown).toEqual([0, 1, 1, 3]);
});

test("FR2, FR22: a search for more keeps the warning, and another search can replace it", async () => {
  answers["/api/suggestions"] = () => Response.json(NONE);
  answers["/api/generated"] = () =>
    Response.json({ ...FOUND, loops: [MADE], avoids_unknown: true });
  await findLoops();
  const more = await screen.findByRole("button", { name: "Show 5 more" });
  const further = { ...MADE, id: "generated-1-2", name: "Another loop" };
  answers["/api/generated"] = () => Response.json({ ...FOUND, loops: [further] });
  await fireEvent.click(more);
  await screen.findByRole("heading", { name: "2 rides fit your day" });
  expect(screen.getByText(/Some rides are left out/)).toBeTruthy();

  const { fetch } = window;
  vi.stubGlobal("fetch", (url: string, options?: RequestInit) =>
    url === "/api/generated"
      ? new Promise((_, stop) => options!.signal!.addEventListener("abort", stop))
      : fetch(url, options),
  );
  await fireEvent.click(screen.getByRole("button", { name: "Show 5 more" }));
  await fireEvent.click(screen.getByRole("button", { name: INCLUDE }));
  await screen.findByRole("heading", { name: "Looking for rides…" });
  await new Promise((done) => setTimeout(done, 50));
  expect(document.activeElement?.id).toBe("loops-title");
});

/** The cards and what holds the place for others, from the top. */
const inList = () =>
  [...document.querySelectorAll("#loops-title ~ ul > li")].map((item) =>
    item.matches("[aria-hidden]") ? "…" : item.querySelector(".heading-sm")!.textContent.trim(),
  );
const isAfter = (one: Element, other: Element) =>
  !!(other.compareDocumentPosition(one) & Node.DOCUMENT_POSITION_FOLLOWING);
/** With a finger or the mouse. For the browser, a click without a count comes from the keyboard. */
const tap = (card: Element) => fireEvent.click(card, { detail: 1 });

test("FR14: a tap right after the order changed opens nothing, but the keyboard does", async () => {
  const again = { ...LOOP, id: "other", name: "Other" };
  let arrive = (_: Loop[]) => {};
  answers["/api/suggestions"] = () =>
    Response.json({ ...FOUND, loops: [{ ...LOOP, forecast: wetter(0.4) }] });
  const later = () =>
    new Promise<Response>((done) => {
      arrive = (loops) => done(Response.json({ ...FOUND, loops }));
    });
  answers["/api/generated"] = later;
  await findLoops();
  await screen.findByText("Looking for more rides…");
  const card = () => screen.getByRole("button", { name: /^Klausen/ });
  const isOpened = () => screen.queryByRole("heading", { name: "Klausen" }) !== null;
  const back = () =>
    fireEvent.click(screen.getByRole("button", { name: /^(All|Back to the list)/ }));
  await tap(card()); // Nothing has moved yet.
  expect(isOpened()).toBe(true);
  await back();

  arrive([MADE]);
  await screen.findByRole("heading", { name: "2 rides fit your day" });
  expect(inList()).toEqual(["Round trip over Ricken", "Klausen"]);
  await tap(card());
  expect(isOpened()).toBe(false);
  expect(card().hasAttribute("disabled")).toBe(false);
  await fireEvent.click(card()); // From the keyboard
  expect(isOpened()).toBe(true);
  await back();
  await new Promise((done) => setTimeout(done, 600));
  await tap(card());
  expect(isOpened()).toBe(true);
  await back();

  // Further ones come at the end, so nothing moves.
  await fireEvent.click(screen.getByRole("button", { name: "Show 5 more" }));
  arrive([{ ...again, isGenerated: true }]);
  await screen.findByRole("heading", { name: "3 rides fit your day" });
  await tap(card());
  expect(isOpened()).toBe(true);
});

const wetter = (rain: number): Forecast => ({
  ...FORECAST,
  outlook: "over",
  over: ["rain"],
  rank: [2, 0, 0, rain],
  parts: [{ ...PART, rain }],
});

test("FR14: further rides come after those already shown, ranked among themselves", async () => {
  const made = (name: string, rain: number) => ({
    ...MADE,
    id: `generated-${name}`,
    name,
    forecast: rain ? wetter(rain) : FORECAST,
  });
  answers["/api/suggestions"] = () => Response.json(NONE);
  answers["/api/generated"] = () =>
    Response.json({ ...FOUND, loops: [made("A", 0.4), made("B", 0.6)] });
  await findLoops();
  const more = await screen.findByRole("button", { name: "Show 5 more" });
  expect(screen.getByText(/None meets your weather limits\. Best first\./)).toBeTruthy();
  answers["/api/generated"] = () =>
    Response.json({ ...FOUND, loops: [made("C", 0.9), made("D", 0.5), made("E", 0)] });
  await fireEvent.click(more);
  await screen.findByRole("heading", { name: "5 rides fit your day" });
  expect(inList()).toEqual(["A", "B", "E", "D", "C"]);
  expect(screen.queryByText(/Best first/)).toBeNull(); // E is better than A.
  expect(screen.getByText(/Newest last\./)).toBeTruthy();

  await fireEvent.click(screen.getByRole("button", { name: /^E / }));
  await fireEvent.click(await screen.findByRole("button", { name: "All 5 rides" }));
  expect(inList()).toEqual(["A", "B", "E", "D", "C"]);

  answers["/api/generated"] = () => Response.json(NONE);
  await fireEvent.click(screen.getByRole("button", { name: "Show 5 more" }));
  await screen.findByText(/found no more rides/);
  expect(screen.getAllByText("New")).toHaveLength(3); // They are still the last ones.
});

test("FR2, QR6: places are held while loops are made, after those already there", async () => {
  let arrive = (_: Response) => {};
  const wait = () => new Promise<Response>((done) => (arrive = done));
  answers["/api/generated"] = wait;
  await findLoops();
  await screen.findByRole("heading", { name: "One ride fits your day" });
  const holders = Array(5).fill("…");
  expect(inList()).toEqual([LOOP.name, ...holders]);
  arrive(Response.json({ ...FOUND, loops: [MADE] })); // Fewer than places
  await screen.findByRole("heading", { name: "2 rides fit your day" });
  expect(inList()).not.toContain("…");

  await fireEvent.click(screen.getByRole("button", { name: "Show 5 more" }));
  expect(inList().slice(2)).toEqual(holders);
  arrive(Response.json({}, { status: 500 }));
  await screen.findByText(/couldn't make more rides/);
  expect(inList()).toHaveLength(2);

  await fireEvent.click(screen.getByRole("button", { name: "Show 5 more" }));
  expect(inList().slice(2)).toEqual(holders);
  arrive(Response.json(NONE));
  await screen.findByText(/found no more rides/);
  expect(inList()).toHaveLength(2);
});

test("QR6: no place is held and no space for the chart is kept without a result", async () => {
  let arrive = (_: Response) => {};
  answers["/api/suggestions"] = () => Response.json(NONE);
  answers["/api/generated"] = () => new Promise<Response>((done) => (arrive = done));
  await findLoops();
  await screen.findByRole("heading", { name: "Looking for rides…" });
  expect(inList()).toHaveLength(5);
  expect(document.querySelector(".kept")).toBeTruthy();
  arrive(Response.json(NONE));
  await screen.findByRole("heading", { name: "No ride fits your day" });
  expect(inList()).toEqual([]);
  expect(document.querySelector(".kept")).toBeNull();

  // A search that is stopped
  await fireEvent.click(screen.getByRole("button", { name: "Change" }));
  await fireEvent.click(await screen.findByRole("button", { name: "Find rides" }));
  await screen.findByRole("heading", { name: "Looking for rides…" });
  await fireEvent.click(screen.getByRole("button", { name: "Change" }));
  expect(document.querySelector(".kept")).toBeNull();
});

test("FR22: the notice about unknown passes comes after the list, with and without rides", async () => {
  const unknown = [{ name: "Klausen", passes: ["Klausen"] }];
  answers["/api/suggestions"] = () => Response.json({ ...NONE, unknown });
  answers["/api/generated"] = () => Response.json({ ...FOUND, loops: [MADE] });
  await findLoops();
  const more = await screen.findByRole("button", { name: "Show 5 more" });
  expect(isAfter(screen.getByRole("button", { name: INCLUDE }), more)).toBe(true);

  answers["/api/generated"] = () => Response.json(NONE);
  await fireEvent.click(screen.getByRole("button", { name: "Change" }));
  await fireEvent.click(await screen.findByRole("button", { name: "Find rides" }));
  await screen.findByRole("heading", { name: "No ride is known to be open" });
  expect(inList()).toEqual([]);
  expect(screen.getByRole("button", { name: INCLUDE })).toBeTruthy();
});

test("QR6, C3: on a phone, each card has a map that loads when it is close", async () => {
  vi.spyOn(Element.prototype, "clientWidth", "get").mockReturnValue(320);
  isDesktop = false;
  await findLoops();
  const card = await screen.findByRole("button", { name: /Klausen.*Small map of the whole ride/ });
  expect(card.querySelector("polyline")).toBeTruthy();
  expect(card.querySelector("img")).toBeNull();
  comeClose[0]!();
  await vi.waitFor(() => expect(card.querySelector("img")).toBeTruthy());
  const picture = card.querySelector("img")!;
  expect(picture.src).toMatch(/^https:\/\/wms\.geo\.admin\.ch\//);
  expect(text(document.querySelector(".credit")!)).toBe(
    "Maps © swisstopo, routes © OpenStreetMap contributors",
  );

  await fireEvent.error(picture); // Without a network, the ride still shows.
  expect(card.querySelector("img")).toBeNull();
  expect(card.querySelector("polyline")).toBeTruthy();
});

test("QR17: beside a map, the cards have none", async () => {
  await findLoops();
  await screen.findByRole("button", { name: /Klausen/ });
  expect(screen.queryByRole("img", { name: /Small map/ })).toBeNull();
  expect(comeClose).toHaveLength(0);
});

test("FR2: without loops picked by hand, the made ones appear alone", async () => {
  answers["/api/suggestions"] = () => Response.json(NONE);
  answers["/api/generated"] = () => Response.json({ ...FOUND, loops: [MADE] });
  await findLoops();
  expect(await screen.findByRole("button", { name: /Ricken/, current: true })).toBeTruthy();
});

test("QR9: the loops picked by hand stay if no others can be made", async () => {
  answers["/api/generated"] = () => Response.json({}, { status: 500 });
  await findLoops();
  expect(await screen.findByText(/Dryline couldn't make rides/)).toBeTruthy();
  expect(screen.getByRole("button", { name: /Klausen/, current: true })).toBeTruthy();
});

test("FR24, QR6: the map highlights the ride whose card the mouse or the keyboard is on", async () => {
  answers["/api/suggestions"] = () => Response.json({ ...FOUND, loops: [LOOP, MADE] });
  await findLoops();
  const card = () => screen.findByRole("button", { name: /^Round trip over Ricken/ });
  const id = () => onMap.pointed?.id;
  await fireEvent.mouseMove(await card());
  expect(id()).toBe(MADE.id);
  await fireEvent.mouseLeave(await card());
  expect(id()).toBeUndefined();
  (await card()).focus();
  expect(id()).toBe(MADE.id);
  // Tab scrolls the list, so that another card comes and goes under a resting mouse.
  const other = screen.getByRole("button", { name: /^Klausen/ });
  await fireEvent.mouseEnter(other);
  await fireEvent.mouseLeave(other);
  expect(id()).toBe(MADE.id);
  (await card()).blur();
  expect(id()).toBeUndefined();

  // Opening it takes the card away before the mouse leaves it.
  await fireEvent.mouseMove(await card());
  await fireEvent.click(await card());
  await screen.findByRole("heading", { name: MADE.name });
  expect(id()).toBeUndefined();

  // Back in the list, its card has the focus. Now another ride is chosen on the map.
  await fireEvent.click(screen.getByRole("button", { name: /All 2 rides/ }));
  await vi.waitFor(async () => expect(document.activeElement).toBe(await card()));
  onMap.onselect!(LOOP);
  await tick();
  expect(id()).toBeUndefined();

  // Neither does the next search keep it.
  await fireEvent.mouseMove(await card());
  await fireEvent.click(screen.getByRole("button", { name: "Change" }));
  expect(id()).toBeUndefined();
});

test("FR2: a made loop says how far it goes there and back on the same road", async () => {
  const dead = { ...MADE, dead_end_metres: 6200 };
  answers["/api/generated"] = () => Response.json({ ...FOUND, loops: [dead] });
  await findLoops();
  const card = await screen.findByRole("button", { name: new RegExp(MADE.name) });
  expect(text(card)).toContain("6 km there and back on the same road.");
  await fireEvent.click(card);
  await screen.findByRole("heading", { name: MADE.name });
  expect(screen.getByText(/6 km there and back on the same road\.$/)).toBeTruthy();
  await fireEvent.click(screen.getByRole("button", { name: /All 2 rides/ }));
  expect(screen.getAllByText("6 km there and back on the same road.")).toHaveLength(1);
});

test("FR2: a ride to a pass and back says so, and isn't called a loop", async () => {
  const back = { ...MADE, id: "back-4", name: "There and back over Ricken", dead_end_metres: 45e3 };
  answers["/api/generated"] = () => Response.json({ ...FOUND, loops: [back] });
  await findLoops();
  const card = await screen.findByRole("button", { name: new RegExp(back.name) });
  expect(text(card)).toContain("45 km there and back on the same road.");
  expect(screen.getByRole("heading", { name: "2 rides fit your day" })).toBeTruthy();
  await fireEvent.click(card);
  await screen.findByRole("heading", { name: back.name });
  expect(screen.getByRole("button", { name: "All 2 rides" })).toBeTruthy();
});

test("FR2: made loops arrive in the list while the rider changes another one", async () => {
  let arrive = () => {};
  answers["/api/generated"] = () =>
    new Promise((done) => {
      arrive = () => done(Response.json({ ...FOUND, loops: [MADE] }));
    });
  await findLoops();
  await openLoop();
  await fireEvent.click(await screen.findByRole("button", { name: "Edit waypoints" }));
  arrive();
  await new Promise((done) => setTimeout(done, 50));
  expect(screen.getByRole("heading", { name: "Waypoints" })).toBeTruthy();
  await fireEvent.click(screen.getByRole("button", { name: "All rides" }));
  expect(await screen.findByRole("heading", { name: "2 rides fit your day" })).toBeTruthy();
});

test("FR2: loops for an earlier search are not added to the next one", async () => {
  const late: (() => void)[] = [];
  answers["/api/generated"] = () =>
    new Promise((done) => {
      late.push(() => done(Response.json({ ...FOUND, loops: [MADE] })));
    });
  await findLoops();
  await fireEvent.click(await screen.findByRole("button", { name: "Change" }));
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  await vi.waitFor(() => expect(late).toHaveLength(2));
  late[0]!();
  await new Promise((done) => setTimeout(done, 50));
  expect(screen.getByRole("heading", { name: "One ride fits your day" })).toBeTruthy();
});

test("FR35, C3: the stops of a made loop count as private, and need no credit", async () => {
  const saved = watchSaving();
  answerOwnRides();
  answers["/api/suggestions"] = () => Response.json(NONE);
  answers["/api/generated"] = () => Response.json({ ...FOUND, loops: [MADE] });
  await findLoops();
  await openLoop();
  await fireEvent.click(await screen.findByRole("button", { name: "Share" }));
  await vi.waitFor(() => expect(sent("/api/shared-stops")).toHaveLength(1));
  const { stops } = sent("/api/shared-stops")[0];
  expect(stops.map((stop: { is_public: boolean }) => stop.is_public)).not.toContain(true);
  await fireEvent.click(screen.getByRole("button", { name: "Close" }));
  await navigate("GPX file");
  expect(saved).toHaveLength(1);
  expect(await saved[0]!.text()).not.toContain("CC BY-SA 4.0");
});

test("FR22: made loops avoid passes with an unknown status, unless the rider wants them", async () => {
  answers["/api/suggestions"] = () => Response.json(NONE);
  answers["/api/generated"] = () =>
    Response.json({ ...FOUND, loops: [MADE], avoids_unknown: true });
  await findLoops();
  expect(await screen.findByText(/Some rides are left out/)).toBeTruthy();
  answers["/api/generated"] = () => Response.json({ ...FOUND, loops: [MADE] });
  await fireEvent.click(screen.getByRole("button", { name: INCLUDE }));
  await vi.waitFor(() => expect(sent("/api/generated")).toHaveLength(2));
  expect(sent("/api/generated")[1].include_unknown).toBe(true);
  await vi.waitFor(() => expect(screen.queryByText(/Some rides are left out/)).toBeNull());
});

const SHUT = {
  name: "Furka",
  status: "closed" as const,
  date: "2026-12-26",
  expires: null,
  source: "https://x.ch/closed",
  lon: 8.6,
  lat: 47.2,
};

test("FR21, FR22: without a ride, closed passes nearby are named, and nothing says that they can be included", async () => {
  const pass = { status: "closed" as const, date: "2026-12-26", expires: null };
  const passes_closed = [
    { ...pass, name: "Far away", source: "https://x.ch/far", lon: 9.2, lat: 47.38 }, // 50 km
    { ...pass, name: "Pragel", source: "A radio station", lon: 8.87, lat: 47.2 },
    { ...pass, name: "Klausen", source: "https://x.ch/klausen", lon: 8.6, lat: 47.2 },
  ];
  const answer = { ...FOUND, passes_closed, avoids_unknown: true };
  // The second answer is newer.
  answers["/api/suggestions"] = () => Response.json({ ...NONE, passes_closed: [] });
  answers["/api/generated"] = () => Response.json({ ...answer, loops: [] });
  await findLoops();
  const box = (await screen.findByText(/^Closed near you/)).closest(".warning")!;
  expect(box.classList).toContain("danger");
  expect([...box.querySelectorAll("li")].map((one) => text(one))).toEqual([
    "Klausen, as of 26 December 2026",
    "Pragel, as of 26 December 2026",
  ]);
  const source = screen.getByRole("link", { name: "Klausen, source" });
  expect(source.getAttribute("href")).toBe("https://x.ch/klausen");
  expect(screen.getByRole("button", { name: INCLUDE })).toBeTruthy();
  expect(screen.queryByRole("button", { name: /anyway/ })).toBeNull();
  cleanup();

  // With one, the map marks them, and only a link after the list is left.
  answers["/api/generated"] = () => Response.json({ ...answer, loops: [MADE] });
  await findLoops();
  await screen.findByText(/Dryline made/);
  expect(screen.queryByText(/^Closed near you/)).toBeNull();
  expect(isAfter(screen.getByRole("button", { name: PLAN }), cards().at(-1)!)).toBe(true);
  const unknown = screen.getByText(/^Pass status unknown/).closest(".warning")!;
  expect(isAfter(unknown, cards().at(-1)!)).toBe(true);
  cleanup();

  // Nothing to plan with if none of them is near.
  passes_closed.splice(1);
  await findLoops();
  await screen.findByText(/Dryline made/);
  expect(screen.queryByRole("button", { name: PLAN })).toBeNull();
});

test("QR9, QR18, FR22: unknown passes and a list that is missing or old share one box", async () => {
  const boxes = async (more: object) => {
    answers["/api/suggestions"] = () => Response.json({ ...NONE, ...more });
    answers["/api/generated"] = () => Response.json({ ...FOUND, loops: [MADE], ...more });
    await findLoops();
    await screen.findByText(/Dryline made/);
    const all = [...document.querySelectorAll("#loops-title ~ .warning p")].map((one) => text(one));
    cleanup();
    return all;
  };
  const missing = { closures_checked: null, available: 1 };
  const old = { closures_checked: "2020-01-01T10:00:00Z" };
  expect(await boxes({ ...missing, avoids_unknown: true })).toEqual([
    "Not all roads are known. There is no list of closed roads right now, so a road on your way can be closed. Some rides are left out, because their passes can be closed, or have snow and ice.",
  ]);
  expect((await boxes({ ...old, avoids_unknown: true })).join()).toMatch(
    /^Not all roads are known\. The list of closed roads is old, from .*, so a road on your way can be closed\. Some rides [^.]*\.$/,
  );
  expect((await boxes(missing)).join()).toMatch(/^No list of closed roads\./);
  expect((await boxes({ avoids_unknown: true })).join()).toBe(
    "Pass status unknown. Some rides are left out. Their passes can be closed, or have snow and ice.",
  );
});

const PLAN = "Plan with closed passes";
const BAN = {
  when: "on Sundays and public holidays, 09:00 to 16:00",
  source: "https://x.ch/ban",
  date: "2026-12-29",
  arrival: null,
  next_day: null,
};
/** Nobody knows whether it is open, but it has a ban. */
const BANNED = { ...SHUT, name: "Weissenstein", status: "unknown" as const, date: null };

test("FR61: a pass with a ban on that day is named above the rides, with the next day without it", async () => {
  const searched: string[] = [];
  const answer = (body: string, loops: Loop[]) => {
    const day: string = JSON.parse(body).date;
    searched.push(day);
    const ban = { ...BAN, next_day: "2030-01-07" };
    // One that is closed anyway wouldn't be there on the other day either.
    const all = [
      { ...BANNED, ban },
      { ...SHUT, ban },
    ];
    const passes_closed = day === "2030-01-07" ? [] : all;
    return Response.json({ ...FOUND, loops, passes_closed });
  };
  answers["/api/suggestions"] = (body) => answer(body, []);
  answers["/api/generated"] = (body) => answer(body, [MADE]);
  await findLoops();
  await screen.findByText(/Dryline made/);
  const box = screen.getByText(/^Closed on this day/).closest(".warning")!;
  expect(box.classList).toContain("danger");
  expect([...box.querySelectorAll("li")].map((one) => text(one))).toEqual([
    "Weissenstein: on Sundays and public holidays, 09:00 to 16:00, as of 29 December 2026",
  ]);
  expect(box.textContent).not.toMatch(/open/);
  expect(isAfter(cards()[0]!, box)).toBe(true);
  expect(screen.getByRole("button", { name: PLAN })).toBeTruthy(); // With the Furka
  await fireEvent.click(screen.getByRole("button", { name: "Show Mon 7 Jan instead" }));
  await vi.waitFor(() => expect(searched.slice(2)).toEqual(["2030-01-07", "2030-01-07"]));
  await vi.waitFor(() => expect(document.activeElement?.id).toBe("loops-title"));
  expect(screen.queryByText(/^Closed on this day/)).toBeNull();
});

test("FR61, FR21: a ride says which ban it goes around, and the file says what is banned", async () => {
  const ban = BAN;
  answers["/api/suggestions"] = () => Response.json({ ...FOUND, loops: [] });
  const avoided = [{ ...BANNED, ban }];
  answers["/api/generated"] = () => Response.json({ ...FOUND, loops: [{ ...MADE, avoided }] });
  await findLoops();
  await screen.findByText(/Dryline made/);
  await fireEvent.click(cards()[0]!);
  expect(text(await screen.findByText(/goes around the/))).toBe(
    `This ride goes around the Weissenstein: closed to motorcycles ${BAN.when}, as of 29 December 2026, source.`,
  );
  const there = { ...BANNED, ban: { ...ban, arrival: "2027-07-04T10:30:00Z" } };
  const file = gpx({ ...LOOP, passes: [there] }, "Way", true);
  expect(file).toContain(`Closed to motorcycles: Weissenstein, ${BAN.when}, as of 29 December`);
  expect(file).not.toContain("Closed when this file was saved");
});

/** A ride over two closed passes, with better weather than the others. */
const AHEAD: Loop = {
  ...MADE,
  id: "network-0-1",
  name: "Round trip over Furka and Susten",
  passes: [
    { ...SHUT, name: "Furka" },
    { ...SHUT, name: "Susten" },
  ],
  forecast: { ...MADE.forecast, rank: [-1] },
};

/** With closed passes only if the rider asks for them. */
async function planAhead() {
  const passes_closed = [{ ...SHUT, name: "Furka" }];
  answers["/api/suggestions"] = () => Response.json({ ...NONE, passes_closed });
  answers["/api/generated"] = (body) =>
    Response.json({
      ...FOUND,
      passes_closed,
      loops: JSON.parse(body).include_closed ? [AHEAD, MADE] : [MADE],
    });
  await findLoops();
  await fireEvent.click(await screen.findByRole("button", { name: "Plan with closed passes" }));
  await screen.findByText(/^Closed passes included/);
  await vi.waitFor(() => expect(cards()).toHaveLength(2));
}

test("FR21: rides over closed passes only if the rider plans ahead, and never as if they were open", async () => {
  await planAhead();
  for (const path of ["/api/suggestions", "/api/generated"])
    expect(sent(path).map((one) => one.include_closed)).toEqual([false, true]);
  expect(document.activeElement?.id).toBe("loops-title");
  expect(screen.getByRole("heading", { name: "2 rides, also over closed passes" })).toBeTruthy();
  const box = screen.getByText(/^Closed passes included/).closest(".warning")!;
  expect(box.classList).toContain("danger");
  expect(isAfter(box, cards().at(-1)!)).toBe(true); // The list stays where it is.
  // Those that nobody can ride now come last, also with better weather.
  expect(cards().map((card) => text(card).includes("Closed: Furka, Susten"))).toEqual([
    false,
    true,
  ]);
  expect(screen.queryByText(/^Closed near you/)).toBeNull();
  await fireEvent.click(screen.getByRole("button", { name: "Leave closed passes out" }));
  await screen.findByRole("heading", { name: "One ride fits your day" });
  expect(sent("/api/generated").at(-1).include_closed).toBe(false);
  expect(screen.getByRole("button", { name: "Plan with closed passes" })).toBeTruthy();
});

test("FR21: only rides over closed passes stay on them later", async () => {
  const copied: string[] = [];
  vi.stubGlobal("navigator", {
    clipboard: { writeText: async (value: string) => void copied.push(value) },
  });
  answerOwnRides({ ...MADE, id: "own" });
  await planAhead();
  await fireEvent.click(cards()[0]!);
  await fireEvent.click(await screen.findByRole("button", { name: "Save on this device" }));
  await fireEvent.click(screen.getByRole("button", { name: "Share" }));
  const copy = () => screen.getByRole<HTMLButtonElement>("button", { name: "Copy link" });
  await vi.waitFor(() => expect(copy().disabled).toBe(false));
  await fireEvent.click(copy());
  const confirm = screen.queryByRole("button", { name: "I understand, share it" });
  if (confirm) await fireEvent.click(confirm);
  await vi.waitFor(() => expect(copied).toHaveLength(1));
  expect(fromLink(new URL(copied[0]!).hash).includeClosed).toBeUndefined();

  const before = sent("/api/rides").length;
  cleanup();
  render(App);
  await fireEvent.click(await screen.findByRole("button", { name: new RegExp(`^${MADE.name}`) }));
  await vi.waitFor(() => expect(sent("/api/rides").length).toBeGreaterThan(before));
  expect(sent("/api/rides").at(-1).include_closed).toBe(false);
  expect(sent("/api/days").at(-1).include_closed).toBe(false);
});

test("FR21, QR6: without an answer, the focus stays on the button for closed passes", async () => {
  const passes_closed = [{ ...SHUT, name: "Furka" }];
  answers["/api/generated"] = () => Response.json({ ...FOUND, passes_closed, loops: [MADE] });
  const works = () => Response.json({ ...NONE, passes_closed });
  const fails = () => Response.json({ detail: "Too busy." }, { status: 503 });
  const answerWith = (answer: () => Response) => (answers["/api/suggestions"] = answer);
  answerWith(works);
  await findLoops();
  const plan = await screen.findByRole("button", { name: "Plan with closed passes" });
  answerWith(fails);
  await fireEvent.click(plan);
  await vi.waitFor(() => expect(document.activeElement?.id).toBe("plan-closed"));
  answerWith(works);
  await fireEvent.click(screen.getByRole("button", { name: "Plan with closed passes" }));
  // None of them is over a closed pass.
  await screen.findByText(/^Closed passes included/);
  expect(screen.queryByRole("heading", { name: /also over closed passes/ })).toBeNull();
  answerWith(fails);
  await fireEvent.click(await screen.findByRole("button", { name: "Leave closed passes out" }));
  await vi.waitFor(() => expect(document.activeElement?.id).toBe("leave-closed"));
});

test("FR21: after a reload, closed passes are left out again", async () => {
  await planAhead();
  cleanup();
  await findLoops();
  await screen.findByRole("button", { name: "Plan with closed passes" });
  expect(sent("/api/generated").at(-1).include_closed).toBe(false);
  expect(screen.queryByText(/^Closed passes included/)).toBeNull();
});

/** Unknown passes are left out unless the rider asks for them, also those that closed ones need. */
function answerByChoice() {
  const passes_closed = [{ ...SHUT, name: "Furka" }];
  const answer = (body: string) => {
    const { include_closed, include_unknown } = JSON.parse(body);
    const loops = [LOOP, ...(include_closed ? [AHEAD] : [])];
    return { ...FOUND, passes_closed, loops, avoids_unknown: !include_closed && !include_unknown };
  };
  answers["/api/suggestions"] = () => Response.json({ ...NONE, passes_closed });
  answers["/api/generated"] = (body) => Response.json(answer(body));
}
const press = async (name: string | RegExp) =>
  fireEvent.click(await screen.findByRole("button", { name }));
/** Through the menu. jsdom can't open it, so `app.e2e.ts` checks that it opens and closes. */
async function navigate(name: "Google Maps" | "GPX file") {
  const button = await screen.findByRole("button", { name: "Navigate" });
  const menu = document.getElementById(button.getAttribute("popovertarget")!)!;
  await fireEvent.click(within(menu).getByText(new RegExp(`^${name}`)));
}
const LEAVE_CLOSED = "Leave closed passes out";
const LEAVE_UNKNOWN = "Leave unknown passes out";
/** What the last search asked for, in both of its requests. */
async function lastChoice(searches: number) {
  await vi.waitFor(() => expect(sent("/api/generated")).toHaveLength(searches));
  const [picked, made] = ["/api/suggestions", "/api/generated"].map((path) => sent(path).at(-1));
  expect(picked.include_unknown).toBe(made.include_unknown);
  expect(picked.include_closed).toBe(made.include_closed);
  return { unknown: made.include_unknown, closed: made.include_closed };
}

test.each([
  ["FR22", INCLUDE, LEAVE_UNKNOWN, { unknown: true, closed: false }],
  ["FR21", "Plan with closed passes", LEAVE_CLOSED, { unknown: false, closed: true }],
])(
  "%s: the choice stays after a change in the form and for a surprise, until it is turned off",
  async (_, include, leave, chosen) => {
    answerByChoice();
    await findLoops();
    await press(include);
    expect(await lastChoice(2)).toEqual(chosen);
    await press("Change");
    await fireEvent.input(screen.getByLabelText("Leave at"), { target: { value: "08:00" } });
    await press("Find rides");
    expect(await lastChoice(3)).toEqual(chosen);
    await screen.findByRole("button", { name: leave });
    await press("Change");
    const draw = vi.spyOn(Math, "random").mockReturnValue(0.99); // The last one
    await press("Surprise me");
    expect(await lastChoice(4)).toEqual(chosen);
    // Never a closed one, although it would be drawn (FR57).
    await vi.waitFor(() => expect(document.activeElement?.textContent).toBe(LOOP.name));
    draw.mockRestore();
    await press("Back to the form");
    await press("Find rides");
    expect(await lastChoice(5)).toEqual(chosen);
    await press(leave);
    expect(await lastChoice(6)).toEqual({ unknown: false, closed: false });
    await screen.findByRole("button", { name: include });
    await press("Change");
    await press("Find rides");
    expect(await lastChoice(7)).toEqual({ unknown: false, closed: false });
    expect(screen.queryByRole("button", { name: leave })).toBeNull();
  },
);

test("FR22: after a reload, unknown passes are left out again", async () => {
  answerByChoice();
  await findLoops();
  await press(INCLUDE);
  const box = (await screen.findByText(/^Unknown passes included/)).closest(".warning")!;
  expect(box.classList).toContain("caution");
  await vi.waitFor(() => expect(isAfter(box, cards().at(-1)!)).toBe(true));
  expect(screen.queryByRole("button", { name: INCLUDE })).toBeNull();
  cleanup();
  await findLoops();
  await screen.findByRole("button", { name: INCLUDE });
  expect(await lastChoice(3)).toEqual({ unknown: false, closed: false });
  expect(screen.queryByText(/^Unknown passes included/)).toBeNull();
});

test("FR21, FR22: with closed passes, nothing says that unknown ones are left out", async () => {
  answerByChoice();
  await findLoops();
  await press(INCLUDE);
  await screen.findByRole("button", { name: LEAVE_UNKNOWN }); // The other one is off until then.
  await press("Plan with closed passes");
  expect(await lastChoice(3)).toEqual({ unknown: true, closed: true });
  await screen.findByRole("button", { name: LEAVE_CLOSED });
  expect(screen.getByText(/^Unknown passes included/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: LEAVE_UNKNOWN })).toBeNull();
  await press(LEAVE_CLOSED);
  expect(await lastChoice(4)).toEqual({ unknown: true, closed: false });
  await press(LEAVE_UNKNOWN);
  expect(await lastChoice(5)).toEqual({ unknown: false, closed: false });
});

test("FR22, QR6: a search that fails doesn't change the choice", async () => {
  answerByChoice();
  await findLoops();
  const works = answers["/api/suggestions"]!;
  const fails = () => Response.json({ detail: "Too busy." }, { status: 503 });
  await screen.findByRole("button", { name: INCLUDE });
  answers["/api/suggestions"] = fails;
  await press(INCLUDE);
  await vi.waitFor(() => expect(document.activeElement?.id).toBe("show-unknown"));
  answers["/api/suggestions"] = works;
  await press("Change");
  await press("Find rides");
  expect(await lastChoice(2)).toEqual({ unknown: false, closed: false });
  await press(INCLUDE);
  await screen.findByRole("button", { name: LEAVE_UNKNOWN });
  answers["/api/suggestions"] = fails;
  await press(LEAVE_UNKNOWN);
  await vi.waitFor(() => expect(document.activeElement?.id).toBe("leave-unknown"));
  answers["/api/suggestions"] = works;
  await press("Change");
  await press("Find rides");
  expect(await lastChoice(4)).toEqual({ unknown: true, closed: false });
});

test("FR29: the start of a file isn't kept, as someone else can live there", async () => {
  localStorage.clear();
  localStorage.setItem("dryline-view", '"full"');
  answerOwnRides();
  render(App);
  const points = LOOP.line.map(([lon, lat]) => `<rtept lat="${lat}" lon="${lon}"/>`);
  const file = new File([`<gpx><rte>${points.join("")}</rte></gpx>`], "a.gpx");
  await fireEvent.change(screen.getByLabelText("Or open a GPX file"), {
    target: { files: [file] },
  });
  await press("Change times");
  await press("Find rides instead");
  await press("Find rides");
  await vi.waitFor(() => expect(sent("/api/suggestions")).toHaveLength(1));
  expect(localStorage.getItem("dryline-start")).toBeNull();
});

test("FR22, FR25: neither a file nor deleting everything changes the choice", async () => {
  answerByChoice();
  answerOwnRides();
  await findLoops();
  await press(INCLUDE);
  await screen.findByRole("button", { name: LEAVE_UNKNOWN });
  await press("Change");
  const points = LOOP.line.map(([lon, lat]) => `<rtept lat="${lat}" lon="${lon}"/>`);
  const file = new File([`<gpx><rte>${points.join("")}</rte></gpx>`], "a.gpx");
  await fireEvent.change(screen.getByLabelText("Or open a GPX file"), {
    target: { files: [file] },
  });
  await press("Change times");
  await press("Find rides instead");
  await press("Find rides");
  expect(await lastChoice(3)).toEqual({ unknown: true, closed: false });
  await screen.findByRole("button", { name: LEAVE_UNKNOWN });
  await fireEvent.click(screen.getByRole("button", { name: "Delete everything", hidden: true }));
  await fireEvent.click(screen.getByRole("button", { name: "Yes, delete it all", hidden: true }));
  await press("Change");
  await chooseZurich(); // The start is gone too.
  await press("Find rides"); // As the list just said
  expect(await lastChoice(4)).toEqual({ unknown: true, closed: false });
});

test("FR21, QR19: a ride over closed passes says so on the ride, saved, shared, and in the file", async () => {
  const saved = watchSaving();
  const copied: string[] = [];
  vi.stubGlobal("navigator", {
    clipboard: { writeText: async (value: string) => void copied.push(value) },
  });
  answerOwnRides({ ...AHEAD, id: "own" });
  await planAhead();
  await fireEvent.click(cards()[1]!);
  const says =
    "Furka, as of 26 December 2026; Susten, as of 26 December 2026. You can't ride there";
  expect(text(screen.getByText(/^Closed\.$/).closest(".warning")!)).toContain(says);

  await navigate("GPX file");
  expect(saved).toHaveLength(0);
  expect(text(screen.getByRole("dialog"))).toContain(says);
  await fireEvent.click(screen.getByRole("button", { name: "I understand, save it" }));
  const file = await saved[0]!.text();
  expect(file.match(/<name>Closed: Round trip over Furka and Susten<\/name>/g)).toHaveLength(2);
  expect(file).toContain("Closed when this file was saved: Furka, as of 26 December 2026 (https");

  await fireEvent.click(screen.getByRole("button", { name: "Save on this device" }));
  await fireEvent.click(screen.getByRole("button", { name: "Share" }));
  await vi.waitFor(() =>
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Copy link" }).disabled).toBe(
      false,
    ),
  );
  // Without this, the server would lead the others around the passes.
  expect(sent("/api/shared-stops").map((one) => one.include_closed)).toEqual([true, true]);
  expect(sent("/api/rides").at(-1).include_closed).toBe(true);
  await fireEvent.click(screen.getByRole("button", { name: "Copy link" }));
  await fireEvent.click(screen.getByRole("button", { name: "I understand, share it" }));
  await vi.waitFor(() => expect(copied).toHaveLength(1));

  cleanup();
  render(App);
  await fireEvent.click(
    await screen.findByRole("button", { name: /^Round trip over Furka and Susten/ }),
  );
  await vi.waitFor(() => expect(sent("/api/rides")).toHaveLength(2));
  expect(sent("/api/rides")[1].include_closed).toBe(true);
  expect(sent("/api/days").at(-1).include_closed).toBe(true);
  expect(text((await screen.findByText(/^Closed\.$/)).closest(".warning")!)).toContain(says);
  await fireEvent.click(screen.getByRole("button", { name: "Edit waypoints" }));
  await fireEvent.click(await screen.findByRole("button", { name: "Change times" }));
  await fireEvent.click(await screen.findByRole("button", { name: "Update your ride" }));
  await vi.waitFor(() => expect(sent("/api/rides")).toHaveLength(3));
  expect(sent("/api/rides")[2].include_closed).toBe(true);

  cleanup();
  location.hash = new URL(copied[0]!).hash;
  render(App);
  await vi.waitFor(() => expect(sent("/api/rides")).toHaveLength(4));
  expect(sent("/api/rides")[3].include_closed).toBe(true);
  expect(text((await screen.findByText(/^Closed\.$/)).closest(".warning")!)).toContain(says);
});

test("FR22: without any loop, unknown passes are named as the reason", async () => {
  answers["/api/suggestions"] = () => Response.json(NONE);
  answers["/api/generated"] = () => Response.json({ ...NONE, avoids_unknown: true });
  await findLoops();
  await screen.findByText(/no good round trip on roads that are known to be open/);
  expect(screen.getByRole("heading", { name: "No ride is known to be open" })).toBeTruthy();
});

test("QR19: a high road that nobody knows has to be confirmed before the export", async () => {
  const saved = watchSaving();
  const high = { ...MADE, unknown_heights: [{ metres: 45_000, height: 1778.4 }] };
  answers["/api/suggestions"] = () => Response.json(NONE);
  answers["/api/generated"] = () => Response.json({ ...FOUND, loops: [high] });
  await findLoops();
  await openLoop();
  await navigate("GPX file");
  expect(saved).toHaveLength(0);
  const dialog = screen.getByRole("dialog", { name: "Before you save this ride" });
  expect(text(dialog)).toContain("High road with unknown status");
  expect(text(dialog)).toContain("1778 m, 45 km from the start");
});

test("QR9: a problem with the loops picked by hand doesn't stop the others", async () => {
  answers["/api/suggestions"] = () => Response.json({}, { status: 500 });
  answers["/api/generated"] = () => Response.json({ ...FOUND, loops: [MADE] });
  await findLoops();
  expect(await screen.findByRole("button", { name: /Ricken/, current: true })).toBeTruthy();
  expect(screen.getByRole("alert").textContent).toContain("picked by hand can't be shown");
  expect(screen.queryByText(/none has been published/)).toBeNull();
  expect(screen.queryByText("No list of closed roads.")).toBeNull();
});

test("QR9: without any answer, the page doesn't say that no loop fits", async () => {
  answers["/api/suggestions"] = () => Response.json(NONE);
  answers["/api/generated"] = () => Response.json({ detail: "Too busy." }, { status: 503 });
  await findLoops();
  expect((await screen.findByRole("alert")).textContent).toContain("Too busy.");
  expect(screen.getByRole("heading", { name: "No rides to show" })).toBeTruthy();
});

test("QR3: a search that nobody waits for any more is stopped", async () => {
  const signals: AbortSignal[] = [];
  const answer = fetch;
  vi.stubGlobal("fetch", (url: string, options?: RequestInit) => {
    if (url !== "/api/generated") return answer(url, options);
    signals.push(options!.signal!);
    return new Promise(() => {});
  });
  await findLoops();
  await fireEvent.click(await screen.findByRole("button", { name: "Change" }));
  expect(signals.map((signal) => signal.aborted)).toEqual([true]);
});

test("QR18: a forecast that gets old while more rides are made is shown as old", async () => {
  const fetched = new Date(Date.now() - 3 * 60 * 60 * 1000 + 300).toISOString();
  const loop = { ...LOOP, forecast: { ...FORECAST, fetched } };
  answers["/api/suggestions"] = () => Response.json({ ...FOUND, loops: [loop] });
  answers["/api/generated"] = async () => {
    await new Promise((done) => setTimeout(done, 600));
    return Response.json(NONE);
  };
  await findLoops();
  await screen.findByRole("button", { name: /Klausen/, current: true });
  await vi.waitFor(() => expect(screen.queryByText("Looking for more rides…")).toBeNull());
  expect(screen.getAllByText(/old forecast/i).length).toBeGreaterThan(1);
});

test("QR18, FR14: a dry forecast that gets old no longer counts as dry in the order", () => {
  const old = Date.parse(FORECAST.fetched!) + 4 * 60 * 60 * 1000;
  const [loop] = aged(FOUND, old).loops;
  expect(loop!.forecast).toMatchObject({ outlook: "unknown", rank: [1, 0, 0, 0] });
});

test("names the shortest loop when none fits, and the closed ones", async () => {
  const shortest = { name: "Sattelegg", riding_seconds: 18_000, break_seconds: 2700 };
  answers["/api/suggestions"] = () =>
    Response.json({
      loops: [],
      shortest,
      closed: [
        {
          name: "Klausen loop",
          passes: [
            { name: "Klausen", status: "closed", source: "https://x.ch/k", date: "2027-01-01" },
            { name: "Albis", status: "closed", source: "Data source: FEDRO", date: "2027-02-01" },
          ],
          road_updated: null,
        },
        { name: "Other loop", passes: [], road_updated: "2027-03-01T00:00:00Z" },
      ],
      unknown: [],
      available: 2,
    });
  await findLoops();
  expect(await screen.findByRole("heading", { name: "No ride fits your day" })).toBeTruthy();
  expect(text(screen.getByText(/shortest one picked by hand is Sattelegg/))).toContain(
    "5 h of riding",
  );
  const closed = screen.getByText(/Left out: Klausen loop/);
  expect(closed.textContent).toMatch(/Klausen is closed, as of 1 January 2027, source\. Albis/);
  expect(closed.textContent).toMatch(/Albis is closed.*reported by the Federal Roads Office\./);
  expect(closed.querySelectorAll("a").length).toBe(1);
  expect(screen.getByText(/Other loop/).textContent).toMatch(/A road on the way.*1 March 2027/);
});

test("FR49: shows the server's message and keeps your entries", async () => {
  answers["/api/suggestions"] = () =>
    Response.json({ detail: "Your start is outside Switzerland." }, { status: 422 });
  await findLoops();
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toBe("Your start is outside Switzerland.");
  expect(screen.getByRole<HTMLInputElement>("combobox", { name: "Start" }).value).toBe(
    "Zürich (ZH)",
  );
});

test("a lost connection gets a clear message", async () => {
  answers["/api/suggestions"] = () => Promise.reject(new TypeError());
  await findLoops();
  expect((await screen.findByRole("alert")).textContent).toContain("can't be reached");
});

test("asks for a start before it searches", async () => {
  render(App);
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  expect(screen.getByRole("alert").textContent).toContain("Choose a start");
  expect(asked).toEqual([]);
});

test("Change brings your entries back", async () => {
  await findLoops();
  await fireEvent.click(await screen.findByRole("button", { name: "Change" }));
  expect(screen.queryByRole("heading", { name: "One ride fits your day" })).toBeNull();
  expect(screen.getByRole<HTMLInputElement>("combobox", { name: "Start" }).value).toBe(
    "Zürich (ZH)",
  );
});

test("FR24: describes the elevation, and says so when it isn't available", async () => {
  await findLoops();
  expect(
    await screen.findByRole("img", { name: "From 408 to 1948 metres above sea level" }),
  ).toBeTruthy();
  await fireEvent.click(screen.getByRole("button", { name: "Change" }));
  answers["profile.json"] = () => new Response("", { status: 503 });
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  expect(await screen.findByText(/elevation profile isn't available/)).toBeTruthy();
});

test("FR26: the search says when it isn't available", async () => {
  answers.SearchServer = () => new Response("", { status: 500 });
  render(App);
  const start = screen.getByRole("combobox", { name: "Start" });
  await fireEvent.input(start, { target: { value: "Zürich" } });
  expect(await screen.findByText(/address search isn't available/)).toBeTruthy();
});

test("FR38: a late location doesn't replace the start you chose", async () => {
  let arrive: PositionCallback = () => {};
  vi.stubGlobal("navigator", {
    geolocation: { getCurrentPosition: (done: PositionCallback) => (arrive = done) },
  });
  render(App);
  await fireEvent.click(screen.getByRole("button", { name: "Use your location" }));
  await chooseZurich();
  arrive({ coords: { longitude: 8.31, latitude: 47.05 } } as GeolocationPosition);
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  await screen.findByRole("heading", { name: "One ride fits your day" });
  const { body } = asked.find(({ url }) => url === "/api/suggestions")!;
  expect(JSON.parse(body).start).toEqual({ lon: 8.54, lat: 47.38 });
});

test("FR26: leaving the field stops the search, and coming back repeats it", async () => {
  render(App);
  const start = screen.getByRole("combobox", { name: "Start" });
  start.focus();
  await fireEvent.input(start, { target: { value: "Zürich" } });
  start.blur();
  await new Promise((done) => setTimeout(done, 300));
  expect(asked).toEqual([]);
  start.focus();
  expect(await screen.findByRole("option", { name: "Zürich (ZH)" })).toBeTruthy();
});

test("QR17: a place can be chosen when the tap moves the focus to it, as in Firefox", async () => {
  render(App);
  const start = screen.getByRole<HTMLInputElement>("combobox", { name: "Start" });
  start.focus();
  await fireEvent.input(start, { target: { value: "Zürich" } });
  const option = await screen.findByRole("option", { name: "Zürich (ZH)" });
  option.focus();
  await tick();
  expect(document.activeElement).toBe(option);
  await fireEvent.click(option);
  expect(start.value).toBe("Zürich (ZH)");
  // Leaving the field still closes the list.
  await fireEvent.input(start, { target: { value: "Zürich" } });
  (await screen.findByRole("option", { name: "Zürich (ZH)" })).focus();
  screen.getByLabelText("Date").focus();
  await tick();
  expect(screen.queryByRole("option", { name: "Zürich (ZH)" })).toBeNull();
  // So does the button beside it, because the list would cover the next fields.
  await fireEvent.input(start, { target: { value: "Zürich" } });
  start.focus();
  await screen.findByRole("option", { name: "Zürich (ZH)" });
  screen.getByRole("button", { name: "Use your location" }).focus();
  await tick();
  expect(screen.queryByRole("option", { name: "Zürich (ZH)" })).toBeNull();
});

test("QR6: the focus stays in place after Change and after an error", async () => {
  await findLoops();
  await fireEvent.click(await screen.findByRole("button", { name: "Change" }));
  await vi.waitFor(() => expect(document.activeElement?.id).toBe("ride"));
  answers["/api/suggestions"] = () => Response.json({ detail: "No." }, { status: 422 });
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  await screen.findByRole("alert");
  await vi.waitFor(() => expect(document.activeElement?.id).toBe("find"));
  await chooseZurich(); // A new start removes the old message.
  expect(screen.queryByRole("alert")).toBeNull();
});

test("without a map, the rest still works", async () => {
  render(App); // The test browser has no WebGL.
  expect(await screen.findByText(/map can't be loaded/)).toBeTruthy();
});

test.each(["simple", "full"])(
  "FR47, FR52, C3, C10: the notice is always there in the %s view, with links",
  (view) => {
    localStorage.setItem("dryline-view", JSON.stringify(view));
    render(App);
    const notice = screen.getByText(/planning aid/);
    expect(text(notice)).toContain("Don't use it while riding");
    expect(notice.closest("details, [hidden], .hidden")).toBeNull();
    // In a new tab, so that a search isn't lost. Screen readers say so.
    for (const [name, page] of [
      ["Sources and limits", "/sources"],
      ["Privacy", "/privacy"],
    ]) {
      const link = screen.getByRole("link", { name: `${name}, opens in a new tab` });
      expect([link.getAttribute("href"), link.getAttribute("target")]).toEqual([page, "_blank"]);
    }
    const code = screen.getByRole("link", { name: "Source code" });
    expect(code.getAttribute("href")).toBe("/api/source");
  },
);

function withForecast(changes: Partial<Forecast>, worst: Partial<Part> = {}) {
  const forecast = {
    ...FORECAST,
    parts: [PART, { ...PART, ...worst, from_metres: 1 }],
    ...changes,
  };
  answers["/api/suggestions"] = () => Response.json({ ...FOUND, loops: [{ ...LOOP, forecast }] });
}

test("FR14: gives the reason, with the chance of rain", async () => {
  await findLoops();
  const reason = "Dry, up to 10% chance of rain, 11 °C at the top.";
  expect(await screen.findByText(reason)).toBeTruthy();
  await openLoop();
  expect(screen.getByText(/^Dry all the way, with up to 10% chance of rain\./)).toBeTruthy();
});

test("FR15: marks rain as over the limit, with amount, chance, and time", async () => {
  withForecast(
    { outlook: "over", over: ["rain"], has_gaps: true },
    { rain: 0.4, rain_probability: 71 },
  );
  await findLoops();
  expect(
    await screen.findByText(/Over your limit: rain from around 10:30, up to 0.4 mm\/h \(71%\)/),
  ).toBeTruthy();
  expect(screen.getByText(/Part of the forecast is missing/)).toBeTruthy();
  expect(await screen.findByText(/^None meets your weather limits\.$/)).toBeTruthy();
});

test("QR18: a missing forecast is never shown as dry", async () => {
  withForecast({ outlook: "unknown", has_gaps: true }, { rain: null, is_complete: false });
  await findLoops();
  expect(await screen.findByText(/Part of the forecast is missing, so it may rain/)).toBeTruthy();
  expect(screen.queryByText(/^Dry[ ,]/)).toBeNull();
  expect(screen.getAllByRole("cell", { name: "unknown", hidden: true })).toHaveLength(1);
  expect(cell("Rain")).toBe("not fully known");
});

test("FR44: says that there is no forecast yet", async () => {
  withForecast({ outlook: "unknown", is_beyond: true });
  await findLoops();
  expect(await screen.findByText(/doesn't reach to the end of the ride yet/)).toBeTruthy();
});

test("FR18: warns about ice, gusts, and thunderstorms", async () => {
  withForecast(
    {},
    { ice: true, temperature: -5.8, gusts: 72, strong_gusts: true, thunderstorm: true },
  );
  await findLoops();
  await openLoop();
  const warning = async (title: string) => text((await screen.findByText(title)).closest("p")!);
  expect(await warning("Ice possible.")).toContain("−6 °C");
  expect(await warning("Strong gusts.")).toContain("72 km/h");
  expect(await warning("Thunderstorm possible.")).toContain("10:30");
});

test("FR43: warns about wet roads and the time after sunset", async () => {
  withForecast({
    wet: { metres: 45_000, earliest: "2027-07-03T09:10:00Z" },
    sunset: "2027-07-03T10:15:00Z",
  });
  await findLoops();
  await openLoop();
  const wet = text((await screen.findByText("Wet roads possible.")).closest("p")!);
  expect(wet).toContain("around 45 km from the start, at 11:10");
  const dark = text(screen.getByText("After sunset.").closest("p")!);
  expect(dark).toContain("sets at 12:15. You may be on the road until 12:30");
});

test("FR43, QR18: says if nobody knows whether the roads are wet", async () => {
  withForecast({ wet: { metres: null, earliest: null } });
  await findLoops();
  await openLoop();
  expect(text((await screen.findByText("Incomplete forecast.")).closest("p")!)).toContain(
    "wet roads",
  );
});

test("FR23: names roadworks and disruptions on the way", async () => {
  const works = { kind: "works", metres: 12_000, updated: "2027-06-30T00:00:00Z" } as const;
  answers["/api/suggestions"] = () =>
    Response.json({
      ...FOUND,
      loops: [
        {
          ...LOOP,
          disruptions: [
            { ...works, is_part_time: true },
            { ...works, kind: "hazard", metres: 30_000, is_part_time: false },
            { ...works, metres: 40_000, updated: "2027-07-01T00:00:00Z", is_part_time: false },
          ],
        },
      ],
    });
  await findLoops();
  await openLoop();
  const roadworks = text((await screen.findByText("Roadworks")).closest("p")!);
  expect(roadworks).toContain("around 12 km (only at certain hours), 40 km from the start");
  expect(text(screen.getByText("Disruption").closest("p")!)).toContain("30 km");
  expect(screen.getByText(/last change 1 July 2027/)).toBeTruthy();
});

test("QR7: names the source, the time, and an old forecast", async () => {
  withForecast({ outlook: "unknown", is_old: true });
  await findLoops();
  await openLoop();
  expect(text((await screen.findByText("Old forecast.")).closest("p")!)).toContain(
    "from Saturday 3 July, 08:00",
  );
  // All credits are on the page about the sources (C3), which the backend's tests check.
  expect(screen.getAllByRole("link", { name: "Open-Meteo" })[0]).toBeTruthy();
});

test("QR9: says when there is no forecast at all, and shows no empty table", async () => {
  const none = {
    ...PART,
    rain: null,
    rain_probability: null,
    temperature: null,
    gusts: null,
    thunderstorm: null,
  };
  withForecast({ outlook: "unknown", has_gaps: true, fetched: null, parts: [none] });
  await findLoops();
  expect(
    await screen.findByText(/forecast isn't available right now, so it may rain/),
  ).toBeTruthy();
  expect(screen.queryByText("Weather in numbers")).toBeNull();
});

test("QR18: the panel never says that there is no rain if a part is missing", async () => {
  withForecast({ outlook: "unknown", has_gaps: true }, { is_complete: false });
  await findLoops();
  await screen.findByRole("slider", { name: "Place along the ride" });
  expect(cell("Rain")).toBe("not fully known");
  expect(screen.getByText("Gaps in the forecast")).toBeTruthy();
  expect(screen.getByText(/, gaps/)).toBeTruthy();
});

test("QR18: a forecast that gets old while the page is open is no longer dry", async () => {
  withForecast({ fetched: new Date().toISOString() });
  await findLoops();
  expect(await screen.findByText(/^Dry[ ,]/)).toBeTruthy();
  await screen.findByText("Dryline found no more rides."); // Afterwards, nothing arrives.
  const later = Date.now() + 3 * 60 * 60 * 1000 + 60_000;
  const clock = vi.spyOn(Date, "now").mockReturnValue(later);
  await fireEvent(document, new Event("visibilitychange"));
  clock.mockRestore();
  expect(await screen.findByText(/The forecast is old, so it may rain/)).toBeTruthy();
  expect(screen.queryByText(/^Dry[ ,]/)).toBeNull();
  expect(document.querySelector(".notes")!.textContent).toBe("Old forecast");
  await openLoop();
  expect(screen.getByText("Old forecast.")).toBeTruthy();
});

test("FR15: says when the chance of rain is unknown", async () => {
  withForecast({}, { rain_probability: null });
  await findLoops();
  expect(await screen.findByText(/^Dry, but the chance of rain is unknown, /)).toBeTruthy();
});

test("FR24, FR15, QR18: the chart tells what is known about each place on the ride", async () => {
  const later = { ...PART, from_metres: 100_000, to_metres: 200_000, rain: 0.4 };
  const gap = {
    ...later,
    least_rain: null,
    temperature: null,
    gusts: null,
    wind: null,
    wind_from: null,
    is_complete: false,
  };
  withForecast({ outlook: "over", over: ["rain"], has_gaps: true, parts: [PART, gap] });
  await findLoops();
  await screen.findByRole("img", { name: "From 408 to 1948 metres above sea level" });
  const place = screen.getByRole("slider", { name: "Place along the ride" });
  const said = () => place.getAttribute("aria-valuetext");
  expect(said()).toBe("None chosen");
  await fireEvent.input(place, { target: { value: "50" } });
  expect(said()).toBe(
    "50 km, 793 m, 10:30–12:30, rain 0.0 mm/h (10%), down to 12 °C, wind up to 12 km/h from the south-west, gusts up to 20 km/h, some sun",
  );
  await fireEvent.input(place, { target: { value: "150" } });
  expect(said()).toBe(
    "150 km, 1563 m, 10:30–12:30, rain up to 0.4 mm/h (10%), temperature unknown, wind unknown, gusts unknown, some sun, gaps in the forecast",
  );
  // Everybody can read it, not only a screen reader.
  const shown = ["Distance", "Elevation", "Arrival", "Rain", "Temp", "Wind / Gusts", "Sky"].map(
    cell,
  );
  expect(shown).toEqual([
    "150 km",
    "1563 m",
    "10:30–12:30",
    "0.4 mm/h + gaps (10%)", // The missing hour can have more.
    "unknown",
    "unknown",
    "some sun",
  ]);
  expect(screen.getByText("Gaps in the forecast")).toBeTruthy();
  await fireEvent.blur(place);
  expect(said()).toBe("None chosen");
  expect(cell("Rain")).toBe("0.4 mm/h + gaps (10%)");
});

test("FR15, FR24: the chart shows the range of the rain, and a chance of rain from 30%", async () => {
  const parts = [
    { ...PART, rain_probability: 29 },
    { ...PART, from_metres: 50_000, rain_probability: 30 },
    { ...PART, from_metres: 100_000, to_metres: 200_000, rain: 1.2, least_rain: 0.4 },
  ].map((part, i) => ({ ...part, to_metres: [50_000, 100_000, 200_000][i]! }));
  withForecast({ outlook: "over", over: ["rain"], parts });
  await findLoops();
  const place = await screen.findByRole("slider", { name: "Place along the ride" });
  await fireEvent.input(place, { target: { value: "150" } });
  expect(place.getAttribute("aria-valuetext")).toContain("rain 0.4–1.2 mm/h (10%)");
  const bars = [...document.querySelectorAll(".bars > span")].map((bar) => bar.children[0]);
  expect(bars.map((bar) => bar?.tagName)).toEqual([undefined, "B", "I"]);
  expect((bars[2] as HTMLElement).style.getPropertyValue("--certain")).toMatch(/^33\.3/);
  // On a computer, the short texts leave more room for the map.
  expect(text(document.querySelector(".key")!)).toMatch(
    /^\s*Rain\s+Depends on place and time\s+30% chance or more/,
  );
  await fireEvent.click(screen.getByRole("button", { name: "Expand" }));
  expect(text(document.querySelector(".key")!)).toMatch(
    /Rain that depends on place and time\s+0\.0 mm\/h, but 30% chance or more/,
  );
  // The numbers and the reason for the order still name the most.
  expect(screen.getByRole("cell", { name: "0.4–1.2 mm/h", hidden: true })).toBeTruthy();
  expect(screen.getAllByText(/up to 1\.2 mm\/h/).length).toBeGreaterThan(0);
});

test("QR18: a ride from this device without the least rain shows only the most", async () => {
  const { least_rain: _, ...saved } = { ...PART, rain: 1.2 };
  withForecast({ outlook: "over", over: ["rain"], parts: [saved] });
  await findLoops();
  const place = await screen.findByRole("slider", { name: "Place along the ride" });
  await fireEvent.input(place, { target: { value: "50" } });
  expect(place.getAttribute("aria-valuetext")).toContain("rain up to 1.2 mm/h (10%)");
  expect(rainRange({ ...saved, rain: 0 })).toBe("0.0 mm/h");
  expect(document.querySelector(".key")!.textContent).not.toMatch(/depends on place/i);
});

test("FR24, QR18: arrows show the strongest wind of each stretch, or that it is unknown", async () => {
  const places = [0, 40_000, 80_000, 120_000, 160_000, 200_000];
  const winds = [
    { wind: 10, wind_from: 0 },
    { wind: 30, wind_from: 270 },
    { wind: 0, wind_from: 0 },
    { wind: null, wind_from: null },
    { wind: undefined, wind_from: undefined }, // Saved before there was wind
  ];
  const parts = winds.map((wind, i) => ({
    ...PART,
    sun: null,
    ...wind,
    from_metres: places[i]!,
    to_metres: places[i + 1]!,
  }));
  withForecast({ parts });
  await findLoops();
  await screen.findByText(/Wind in km\/h/);
  const shown = [...document.querySelectorAll<HTMLElement>(".stretches span")];
  expect(shown.map((one) => one.textContent.trim())).toEqual(["10", "30", "30", "?", "?", "?"]);
  // From the west, so the arrow points to the east.
  expect(shown[1]!.querySelector("svg")!.style.getPropertyValue("rotate")).toBe("450deg");
  expect(screen.getByRole("cell", { name: "0 km/h", hidden: true })).toBeTruthy();
});

test("FR51, QR18: the chart shows the sun of each stretch, or that it is unknown", async () => {
  const looks = ["sunny", "part_shadow", "shadow", "cloudy", null, undefined] as const;
  const parts = looks.map((sun, i) => ({
    ...PART,
    sun,
    wind: null,
    from_metres: (i * 200_000) / 6,
    to_metres: ((i + 1) * 200_000) / 6,
  }));
  withForecast({ parts });
  await findLoops();
  await fireEvent.click(await screen.findByRole("button", { name: "Expand" }));
  await screen.findByText(/Mountain shadow, without trees and buildings/);
  const shown = [...document.querySelectorAll(".stretches span")];
  const drawn = shown.map((one) => one.querySelector("svg")?.classList[1] ?? one.textContent);
  expect(drawn).toEqual(["sunny", "part_shadow", "shadow", "cloudy", "?", "?"]);
  const place = screen.getByRole("slider", { name: "Place along the ride" });
  await fireEvent.input(place, { target: { value: "90" } });
  expect(place.getAttribute("aria-valuetext")).toContain("in mountain shadow");
  await fireEvent.input(place, { target: { value: "190" } });
  expect(place.getAttribute("aria-valuetext")).toContain("sun unknown");
});

test("QR18: if no stretch is fully known, the sun is only in the text and the numbers", async () => {
  withForecast({ parts: [PART, { ...PART, from_metres: 1, to_metres: 200_000, sun: null }] });
  await findLoops();
  await screen.findByRole("slider", { name: "Place along the ride" });
  expect(document.querySelector(".stretches .sky")).toBeNull();
  expect(document.querySelectorAll(".stretches")).toHaveLength(1); // The wind
});

test("FR51: a stretch shows what most of it is, and the less sunny of two", () => {
  const along = (...looks: Part["sun"][]) =>
    sunAlong(
      looks.map((sun, i) => ({ ...PART, sun, from_metres: i, to_metres: i + 1 })),
      looks.length,
      1,
    );
  expect(along("sunny", "sunny", "shadow")).toEqual(["sunny"]);
  expect(along("sunny", "shadow")).toEqual(["shadow"]);
  expect(along("sunny", "sunny", null)).toEqual([null]);
  expect(along()).toEqual([null]);
});

test("FR24, QR18: the key names the rain, but only if there is some", async () => {
  withForecast({ parts: [{ ...PART, to_metres: 200_000, rain: 1, least_rain: 1 }] });
  await findLoops();
  await screen.findByText(/Wind in km\/h/);
  const key = () =>
    [...document.querySelectorAll(".key span")].map((one) => one.textContent.trim());
  expect(key()).toContain("Rain");
  cleanup();
  withForecast({ parts: [{ ...PART, to_metres: 200_000, rain: 0, least_rain: 0 }] });
  await findLoops();
  await screen.findByText(/Wind in km\/h/);
  expect(key()).not.toContain("Rain");
});

test("QR18: a calm stretch says 0, without an arrow", async () => {
  withForecast({ parts: [{ ...PART, to_metres: 200_000, wind: 0, wind_from: 0, sun: null }] });
  await findLoops();
  await screen.findByText(/Wind in km\/h/);
  const shown = [...document.querySelectorAll(".stretches span")];
  expect(shown.map((one) => one.textContent.trim())).toEqual(Array(6).fill("0"));
  expect(document.querySelector(".stretches svg.arrow")).toBeNull();
});

test("QR18: without any wind, there are no arrows", async () => {
  withForecast({ parts: [{ ...PART, wind: null, wind_from: null, sun: null }] });
  await findLoops();
  const place = await screen.findByRole("slider", { name: "Place along the ride" });
  await fireEvent.input(place, { target: { value: "50" } });
  expect(place.getAttribute("aria-valuetext")).toContain("wind unknown");
  expect(conditions({ ...PART, wind: 0 }, false)).toContain("wind 0 km/h");
  expect(document.querySelector(".stretches")).toBeNull();
});

test.each([
  [{ rain_probability: 45 }, {}, "0.0 mm/h (up to 45%)", undefined],
  [{ rain_probability: null }, {}, "0.0 mm/h (chance ?)", undefined],
  [
    { rain_probability: 80 },
    { is_old: true, outlook: "unknown" as const },
    "0.0 mm/h (up to 80%)",
    "Old forecast",
  ],
])(
  "FR15, QR18: without rain, the chart names the chance: %o",
  async (part, forecast, rain, note) => {
    withForecast(forecast, part);
    await findLoops();
    await screen.findByRole("slider", { name: "Place along the ride" });
    expect(cell("Rain")).toBe(rain);
    expect(document.querySelector(".notes")?.textContent).toBe(note);
  },
);

test("QR18: a place with a missing hour isn't marked as one without rain", async () => {
  const gap = { least_rain: null, rain_probability: 40, is_complete: false };
  withForecast({ outlook: "unknown", has_gaps: true }, gap);
  await findLoops();
  await screen.findByRole("slider", { name: "Place along the ride" });
  expect(document.querySelector(".bars .missing")).toBeTruthy();
  expect(screen.getByRole("cell", { name: "0.0 mm/h, partly unknown", hidden: true })).toBeTruthy();
  expect(document.querySelector(".bars b")).toBeNull();
});

test("FR24: the place is gone with the ride, and its text stays while the chart is folded", async () => {
  const other = { ...MADE, line: [START, [8.6, 47.4], START] } as Loop;
  answers["/api/suggestions"] = () => Response.json({ ...FOUND, loops: [LOOP, other] });
  await findLoops();
  await screen.findByRole("heading", { name: "2 rides fit your day" });
  const choose = () =>
    fireEvent.input(screen.getByRole("slider", { name: "Place along the ride" }), {
      target: { value: "50" },
    });
  await choose();
  await fireEvent.click(screen.getByRole("button", { name: "Minimize" }));
  expect(screen.queryByRole("slider", { name: "Place along the ride" })).toBeNull();
  const brief = document.querySelector(".brief")!;
  expect(brief.textContent.trim()).toMatch(/^50 km, 793 m · Rain 0\.0 mm\/h/);
  await fireEvent.click(screen.getByRole("button", { name: /Ricken/ }));
  await vi.waitFor(() => expect(brief.textContent).not.toMatch(/50 km, /));
  await fireEvent.click(screen.getByRole("button", { name: "Compact" }));
  expect(
    screen.getByRole("slider", { name: "Place along the ride" }).getAttribute("aria-valuetext"),
  ).toBe("None chosen");
});

test("FR24: dragging the chart open on a ride without a forecast doesn't open the next one", async () => {
  vi.spyOn(Element.prototype, "setPointerCapture").mockImplementation(() => {});
  const none = { ...LOOP, id: "none", name: "No forecast", line: [START, [8.6, 47.4], START] };
  const empty = { ...none, forecast: { ...FORECAST, outlook: "unknown", parts: [] } };
  answers["/api/suggestions"] = () => Response.json({ ...FOUND, loops: [empty, LOOP] });
  await findLoops();
  const pull = async () => {
    const head = document.querySelector(".dock .head")!;
    await fireEvent.pointerDown(head, { clientY: 700, button: 0 });
    await fireEvent.pointerMove(head, { clientY: 300 });
    await fireEvent.pointerUp(head);
  };
  await screen.findByRole("button", { name: "Compact", pressed: true });
  await pull();
  await fireEvent.click(document.querySelectorAll("button.choice")[1]!);
  await vi.waitFor(() =>
    expect(screen.getByRole("button", { name: "Expand" })).toHaveProperty("disabled", false),
  );
  expect(screen.getByRole("button", { name: "Compact", pressed: true })).toBeTruthy();
  await pull();
  expect(screen.getByRole("button", { name: "Expand", pressed: true })).toBeTruthy();
});

test("FR24: the numbers and the chart show the same place", async () => {
  const parts = [0, 100_000].map((from) => ({
    ...PART,
    from_metres: from,
    to_metres: from + 100_000,
  }));
  withForecast({ parts });
  await findLoops();
  const slider = await screen.findByRole<HTMLInputElement>("slider", {
    name: "Place along the ride",
  });
  const numbers = screen.getByRole("button", { name: "Weather in numbers" });
  expect(numbers.getAttribute("aria-expanded")).toBe("false");
  await fireEvent.click(numbers); // Makes room for them
  expect(screen.getByRole("button", { name: "Expand", pressed: true })).toBeTruthy();
  const rows = screen.getAllByRole("row").slice(1);
  const active = () => rows.map((row) => row.classList.contains("active"));
  await fireEvent.input(slider, { target: { value: "150" } });
  expect(active()).toEqual([false, true]);
  await fireEvent.click(rows[0]!);
  expect(active()).toEqual([true, false]);
  expect(slider.value).toBe("50"); // The middle of that part
  const table = screen.getByRole("region", { name: "Weather in numbers" });
  await fireEvent.keyDown(table, { key: "ArrowDown" });
  expect(slider.value).toBe("150");
  await fireEvent.blur(table);
  expect(active()).toEqual([false, false]);
  await fireEvent.click(screen.getByRole("button", { name: "Compact" }));
  expect(numbers.getAttribute("aria-expanded")).toBe("false");
});

test("FR24: on a phone, the place is gone with the chart, and with the ride", async () => {
  isDesktop = false;
  await findLoops();
  await openLoop();
  const slider = () => screen.getByRole("slider", { name: "Place along the ride" });
  await fireEvent.input(slider(), { target: { value: "50" } });
  expect(screen.getByText("50 km")).toBeTruthy();
  await fireEvent.click(screen.getByRole("button", { name: "Back to the list" }));
  await openLoop();
  expect(slider().getAttribute("aria-valuetext")).toBe("None chosen");
});

test("QR9, QR18: a ride without any forecast part says that the weather is unknown", async () => {
  withForecast({ outlook: "unknown", has_gaps: true, fetched: null, parts: [] });
  await findLoops();
  const place = await screen.findByRole("slider", { name: "Place along the ride" });
  const weather = () => ["Arrival", "Rain", "Temp", "Wind / Gusts", "Sky"].map(cell);
  expect(weather()).toEqual(Array(5).fill("unknown"));
  await fireEvent.input(place, { target: { value: "50" } });
  expect(weather()).toEqual(Array(5).fill("unknown"));
  expect(place.getAttribute("aria-valuetext")).toContain("weather unknown");
});

test("FR24: the chart follows the mouse, and stays where a finger was", async () => {
  await findLoops();
  await screen.findByRole("img", { name: /metres above sea level/ });
  const place = screen.getByRole<HTMLInputElement>("slider", { name: "Place along the ride" });
  const plot = place.parentElement!;
  plot.getBoundingClientRect = () => ({ left: 100, width: 400 }) as DOMRect;
  await fireEvent.pointerMove(plot, { clientX: 200 });
  expect(place.value).toBe("50");
  await fireEvent.pointerLeave(plot, { pointerType: "touch" });
  expect(place.value).toBe("50");
  // Scrolling past it begins like a tap, and then the browser takes over.
  await fireEvent.pointerDown(plot, { clientX: 400 });
  expect(place.value).toBe("150");
  await fireEvent.pointerCancel(plot);
  expect(place.value).toBe("50");
  await fireEvent.pointerMove(plot, { clientX: 900 }); // Past the end
  expect(place.value).toBe("200");
  await fireEvent.pointerLeave(plot, { pointerType: "mouse" });
  expect(place.getAttribute("aria-valuetext")).toBe("None chosen");
});

test("FR18: a temperature just above the ice limit is not rounded down to it", () => {
  expect(degrees(3.4)).toBe("3.4 °C");
  expect(degrees(3.6)).toBe("4 °C");
  expect(degrees(3)).toBe("3 °C");
});

test("FR24: temperatures stay visible if only the rain is missing", async () => {
  const cold = { ...PART, rain: null, temperature: -2, ice: true, is_complete: false };
  withForecast({ outlook: "unknown", has_gaps: true, parts: [cold] });
  await findLoops();
  expect(await screen.findByText(/Part of the forecast is missing, so it may rain/)).toBeTruthy();
  expect(screen.getByText("Weather in numbers")).toBeTruthy();
});

test("FR22: loops over unknown passes appear only after a clear warning", async () => {
  const asked: { include_unknown: boolean }[] = [];
  answers["/api/suggestions"] = (body) => {
    asked.push(JSON.parse(body));
    return Response.json(
      asked.length === 1
        ? { ...FOUND, loops: [], unknown: [{ name: "Klausen", passes: ["Albis", "Klausen"] }] }
        : FOUND,
    );
  };
  await findLoops();
  expect(await screen.findByRole("heading", { name: "No ride is known to be open" })).toBeTruthy();
  expect(screen.getByText("Pass status unknown.")).toBeTruthy();
  await fireEvent.click(screen.getByRole("button", { name: INCLUDE }));
  expect(await screen.findByRole("heading", { name: "One ride fits your day" })).toBeTruthy();
  expect(asked.map((one) => one.include_unknown)).toEqual([false, true]);
});

const OPEN = {
  name: "Klausen",
  status: "open" as const,
  source: "https://example.org/",
  date: "2027-07-01",
  expires: "2027-08-01",
};

test("FR21: an open pass shows its source and age", async () => {
  answers["/api/suggestions"] = () =>
    Response.json({ ...FOUND, loops: [{ ...LOOP, passes: [OPEN] }] });
  await findLoops();
  await openLoop();
  expect(text(await screen.findByText(/open, as of/))).toContain("1 July 2027");
  expect(screen.getByRole("link", { name: "source" }).getAttribute("href")).toBe(OPEN.source);
  expect(screen.queryByText("Pass status unknown.")).toBeNull();
});

/** Collects saved files, because jsdom has no downloads. */
function watchSaving() {
  const saved: Blob[] = [];
  URL.createObjectURL = (file) => {
    saved.push(file as Blob);
    return "blob:test";
  };
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  return saved;
}

test("QR19: a ride with warnings is saved only after they are confirmed", async () => {
  const saved = watchSaving();
  withForecast({}, { ice: true, temperature: -2 });
  await findLoops();
  await openLoop();
  await navigate("GPX file");
  expect(saved).toHaveLength(0);
  const dialog = screen.getByRole("dialog", { name: "Before you save this ride" });
  expect(text(dialog)).toMatch(/Danger: Ice possible.*Pass status unknown/);
  // The shape and colour of each are its own (FR18).
  expect(dialog.querySelectorAll(".warning.danger svg.danger")).toHaveLength(1);
  expect(dialog.querySelectorAll(".warning.caution svg.caution")).toHaveLength(1);
  await fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(saved).toHaveLength(0);
  await navigate("GPX file");
  await fireEvent.click(screen.getByRole("button", { name: "I understand, save it" }));
  expect(saved).toHaveLength(1);
});

test("FR25: a ride without warnings is saved at once", async () => {
  const saved = watchSaving();
  answers["/api/suggestions"] = () =>
    Response.json({ ...FOUND, loops: [{ ...LOOP, passes: [OPEN] }] });
  await findLoops();
  await openLoop();
  await navigate("GPX file");
  expect(saved).toHaveLength(1);
  expect(saved[0]!.type).toBe("application/gpx+xml");
});

test("QR4, C3: the file is valid XML with the whole track and the credits", async () => {
  const file = gpx({ ...LOOP, name: "A & <B>" }, 'From Start "1" and back', true);
  // A closed road without a pass counts too (FR21). The name is only for the device.
  const closed_road = { metres: 1000, updated: "2026-12-26T08:00:00Z" } as Loop["closed_road"];
  const shut = gpx({ ...LOOP, passes: [], closed_road }, "Way", true);
  expect(shut).toContain(`<name>Closed: ${LOOP.name}</name>`);
  expect(shut).toContain("a road on the way, as of 26 December 2026 (Federal Roads Office)");
  expect((await readGpx(new File([shut], "a.gpx"))).name).toBe(LOOP.name);
  const parsed = new DOMParser().parseFromString(file, "application/xml");
  expect(parsed.querySelector("parsererror")).toBeNull();
  expect(parsed.querySelector("trk > name")!.textContent).toBe("A & <B>");
  const points = [...parsed.querySelectorAll("trkpt")];
  expect(points.map((point) => [point.getAttribute("lon"), point.getAttribute("lat")])).toEqual(
    LOOP.line.map((position) => position.map(String)),
  );
  expect(parsed.querySelector("desc")!.textContent).toContain("OpenStreetMap contributors");
  expect(parsed.querySelector("desc")!.textContent).toContain("CC BY-SA 4.0");
});

test("QR4: the track keeps every bend, also if start and end are the same place", () => {
  const straight: [number, number][] = [8.5, 8.501, 8.502].map((lon) => [lon, 47]);
  const bend: [number, number] = [8.502, 47.0001]; // 11 m
  const line = [...straight, bend, straight[0]!];
  expect(thin(line)).toEqual([straight[0], straight[2], bend, straight[0]]);
});

test("QR19: a forecast that gets old just before or during the question is confirmed too", async () => {
  const saved = watchSaving();
  withForecast({ fetched: new Date().toISOString() }, { ice: true, temperature: -2 });
  await findLoops();
  await openLoop();
  await navigate("GPX file");
  const dialog = screen.getByRole("dialog", { name: "Before you save this ride" });
  expect(document.activeElement?.id).toBe("save-title");
  expect(text(dialog)).not.toContain("Old forecast");
  const clock = vi.spyOn(Date, "now").mockReturnValue(Date.now() + 3 * 60 * 60 * 1000 + 1000);
  await fireEvent.click(screen.getByRole("button", { name: "I understand, save it" }));
  expect(saved).toHaveLength(0);
  expect(text(dialog)).toContain("Old forecast");
  await fireEvent.click(screen.getByRole("button", { name: "I understand, save it" }));
  expect(saved).toHaveLength(1);
  clock.mockRestore();
});

test("QR9: says when closed roads aren't checked, and when they were", async () => {
  await findLoops();
  await openLoop();
  const line = () => text(screen.getByText(/· Clos/));
  expect(line()).toContain(
    "Forecast Saturday 3 July, 08:00 (Open-Meteo) · Closures Saturday 3 July, 08:00",
  );
  await fireEvent.click(screen.getByRole("button", { name: "Back to the list" }));
  answers["/api/suggestions"] = () => Response.json({ ...FOUND, closures_checked: null });
  await fireEvent.click(screen.getByRole("button", { name: "Change" }));
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  expect(await screen.findByText("No list of closed roads.")).toBeTruthy();
  await openLoop();
  expect(screen.getByText("No list of closed roads.")).toBeTruthy();
  expect(screen.queryByText(/Closures/)).toBeNull(); // The warning says it.
});

test("QR18, QR19: an old list of closed roads and the place of a closure are named", async () => {
  const [loop] = FOUND.loops;
  const closure = { metres: 84_200, updated: "2026-06-01T00:00:00Z", is_part_time: false };
  answers["/api/suggestions"] = () =>
    Response.json({
      ...FOUND,
      loops: [{ ...loop, possible_closures: [closure] }],
      closures_checked: "2020-01-01T00:00:00Z",
    });
  await findLoops();
  await openLoop();
  expect(await screen.findByText("Old list of closed roads.")).toBeTruthy();
  expect(screen.getByText(/around 84 km from the start/)).toBeTruthy();
});

test("C4: links to the notices of the host if they are set", async () => {
  answers["/api/host"] = () => Response.json({ legal_url: "https://example.org/l" });
  render(App);
  const link = await screen.findByRole("link", { name: "Legal notice" });
  expect(link.getAttribute("href")).toBe("https://example.org/l");
  expect(screen.getByRole("link", { name: /^Privacy/ }).getAttribute("href")).toBe("/privacy");
});

/** The rider's own ride, and what the server makes of a shared one. */
const START = [8.54, 47.38];
const SHARED_LINE: [number, number][] = [
  [8.75, 47.13],
  [8.85, 46.87],
  [8.75, 47.13],
];
const FAR = { name: "Shell", lon: 8.75, lat: 47.13, metres_from_start: 31_000, is_close: false };
const NEAR = { name: "Avia", lon: 8.55, lat: 47.37, metres_from_start: 1200, is_close: true };

function answerOwnRides(loop: Loop = { ...LOOP, id: "own", description: "" }) {
  answers["/api/rides"] = (body) => {
    const { stops } = JSON.parse(body);
    const isShared = stops[0].lon !== START[0];
    const line = isShared ? SHARED_LINE : loop.line;
    return Response.json({ ...FOUND, loops: [{ ...loop, line }] });
  };
  answers["/api/shared-stops"] = (body) =>
    Response.json(
      JSON.parse(body).meeting
        ? { proposed: [], stops: SHARED_LINE, seconds_to_meeting: 2400 }
        : { proposed: [FAR, NEAR], stops: [], seconds_to_meeting: null },
    );
}

const sent = (path: string) =>
  asked.filter(({ url }) => url === path).map(({ body }) => JSON.parse(body));

test("FR4: waypoints can be moved, removed, and added", async () => {
  vi.useFakeTimers({ toFake: ["Date"], now: Date.parse("2026-12-28T10:10+01:00") });
  answerOwnRides();
  await findLoops();
  await openLoop();
  await fireEvent.click(await screen.findByRole("button", { name: "Edit waypoints" }));
  await fireEvent.click(screen.getByRole("button", { name: "2 Klausen" }));
  await fireEvent.click(screen.getByRole("button", { name: "Move waypoint 2, Klausen up" }));
  await vi.waitFor(() => expect(sent("/api/rides")).toHaveLength(1));
  expect(sent("/api/rides")[0]).toMatchObject({
    stops: [
      { lon: 8.54, lat: 47.38 },
      { lon: 8.85, lat: 46.87 },
      { lon: 8.75, lat: 47.13 },
      { lon: 8.54, lat: 47.38 },
    ],
    leave: "11:00",
    back: "16:30",
  });
  expect(screen.getByText("Klausen is now waypoint 1.")).toBeTruthy();
  expect(await screen.findByRole("heading", { name: "Klausen" })).toBeTruthy();
  await vi.waitFor(() =>
    expect(document.activeElement?.getAttribute("aria-label")).toBe(
      "Move waypoint 1, Klausen down",
    ),
  );
  await fireEvent.click(screen.getByRole("button", { name: "2 Einsiedeln" }));
  await fireEvent.click(screen.getByRole("button", { name: "Remove waypoint 2, Einsiedeln" }));
  await vi.waitFor(() => expect(sent("/api/rides").at(-1).stops).toHaveLength(3));
  await fireEvent.input(screen.getByRole("combobox", { name: "Add a waypoint" }), {
    target: { value: "Zürich" },
  });
  await fireEvent.click(await screen.findByRole("option", { name: "Zürich (ZH)" }));
  await vi.waitFor(() => expect(sent("/api/rides").at(-1).stops).toHaveLength(4));
  await fireEvent.click(screen.getByRole("button", { name: "All rides" }));
  expect(await screen.findByRole("heading", { name: "One ride fits your day" })).toBeTruthy();
});

test("FR4: the chosen waypoint shows its buttons, and one without a name says what is near", async () => {
  answerOwnRides();
  answers["/api/near"] = () => Response.json({ names: ["Uster"] });
  await findLoops();
  await openLoop();
  await fireEvent.click(await screen.findByRole("button", { name: "Edit waypoints" }));
  expect(screen.queryByRole("button", { name: /^(Move|Remove) waypoint/ })).toBeNull();
  const second = screen.getByRole("button", { name: "2 Klausen" });
  await fireEvent.click(second);
  expect(second.getAttribute("aria-expanded")).toBe("true");
  await fireEvent.click(screen.getByRole("button", { name: "1 Einsiedeln" }));
  expect(second.getAttribute("aria-expanded")).toBe("false");
  expect(screen.getAllByRole("button", { name: /^Remove waypoint/ })).toHaveLength(1);
  await fireEvent.click(screen.getByRole("button", { name: "1 Einsiedeln" }));
  expect(screen.queryByRole("button", { name: /^Remove waypoint/ })).toBeNull();
  // A place with a name needs no other one.
  expect(sent("/api/near")).toHaveLength(0);
  await fireEvent.click(second);
  onMap.onmove!(1, [8.7, 47.3]);
  const moved = await screen.findByRole("button", { name: "2 Near Uster" });
  expect(moved.getAttribute("aria-expanded")).toBe("true");
  expect(onMap.marked).toBe(1);
  expect(screen.getByRole("button", { name: "Remove waypoint 2, near Uster" })).toBeTruthy();
  expect(sent("/api/near")).toEqual([{ points: [{ lon: 8.7, lat: 47.3 }] }]);
  // A tap on the map adds one that nobody named either, and without an answer it has its number.
  answers["/api/near"] = () => new Response("", { status: 500 });
  onMap.onpick([8.6, 47.2]);
  expect(await screen.findByRole("button", { name: /^(\d) Waypoint \1$/ })).toBeTruthy();
  // The town is not the name of the place, so it doesn't leave this list.
  expect(JSON.stringify({ ...localStorage })).not.toContain("Uster");
});

test("FR4, FR18, QR6: a new warning is below the waypoints, and is announced", async () => {
  answerOwnRides({ ...LOOP, passes: [{ ...OPEN, status: "closed" }] });
  await findLoops();
  await openLoop();
  await fireEvent.click(await screen.findByRole("button", { name: "Edit waypoints" }));
  const title = screen.getByRole("heading", { name: "Klausen" });
  await fireEvent.click(screen.getByRole("button", { name: "2 Klausen" }));
  await fireEvent.click(screen.getByRole("button", { name: "Move waypoint 2, Klausen up" }));
  const news = await screen.findByText(/^Calculated again\. New warnings: Closed, Klausen\.$/);
  expect(news.getAttribute("role")).toBe("status");
  const warning = screen.getByText("Closed.").closest("p")!;
  const waypoints = screen.getByRole("heading", { name: "Waypoints" });
  expect(waypoints.compareDocumentPosition(warning)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  // A longer name could need another line, which would move the waypoints.
  expect(title.textContent).toBe("Klausen");
  await fireEvent.click(screen.getByRole("button", { name: "2 Einsiedeln" }));
  await fireEvent.click(screen.getByRole("button", { name: "Move waypoint 2, Einsiedeln up" }));
  expect(await screen.findByText("Calculated again. No new warnings.")).toBeTruthy();
});

test("FR4: a change that no road allows is taken back", async () => {
  answers["/api/rides"] = () =>
    Response.json({ detail: "No road connects these places." }, { status: 422 });
  await findLoops();
  await openLoop();
  await fireEvent.click(await screen.findByRole("button", { name: "Edit waypoints" }));
  await fireEvent.click(screen.getByRole("button", { name: "2 Klausen" }));
  await fireEvent.click(screen.getByRole("button", { name: "Remove waypoint 2, Klausen" }));
  expect((await screen.findByRole("alert")).textContent).toContain("No road connects");
  expect(screen.getByRole("button", { name: "Remove waypoint 2, Klausen" })).toBeTruthy();
  expect(screen.getByRole("heading", { name: "Klausen" })).toBeTruthy();
});

test("FR4: a drag that no road allows keeps the waypoint chosen", async () => {
  answers["/api/near"] = () => Response.json({ names: ["Uster"] });
  answers["/api/rides"] = () =>
    Response.json({ detail: "No road connects these places." }, { status: 422 });
  await findLoops();
  await openLoop();
  await fireEvent.click(await screen.findByRole("button", { name: "Edit waypoints" }));
  await fireEvent.click(screen.getByRole("button", { name: "2 Klausen" }));
  onMap.onmove!(1, [8.7, 47.3]);
  await screen.findByRole("alert");
  const row = screen.getByRole("button", { name: "2 Klausen" });
  expect(row.getAttribute("aria-expanded")).toBe("true");
  expect(onMap.marked).toBe(1);
});

test("FR21: an own ride over a closed pass or road is clearly marked", async () => {
  answerOwnRides({
    ...LOOP,
    id: "own",
    passes: [{ ...OPEN, status: "closed" }],
    closed_road: { metres: 42_000, updated: "2027-06-30T00:00:00Z", is_part_time: false },
  });
  await findLoops();
  await openLoop();
  await fireEvent.click(await screen.findByRole("button", { name: "Edit waypoints" }));
  await fireEvent.click(screen.getByRole("button", { name: "2 Klausen" }));
  await fireEvent.click(screen.getByRole("button", { name: "Move waypoint 2, Klausen up" }));
  expect(text((await screen.findByText("Closed.")).closest("p")!)).toContain("Klausen, as of");
  expect(text(screen.getByText("Closed road.").closest("p")!)).toContain("42 km");
  expect(screen.queryByText("Pass status unknown.")).toBeNull();
});

test("FR25: a GPX file becomes a ride", async () => {
  answerOwnRides();
  answers["/api/tracks"] = () =>
    Response.json({ stops: [START, [8.85, 46.87], START], missed_metres: 0 });
  render(App);
  const points = [START, [8.85, 46.87], START].map(
    ([lon, lat]) => `<trkpt lat="${lat}" lon="${lon}"/>`,
  );
  const file = new File([`<gpx><trk><name>My day</name>${points.join("")}</trk></gpx>`], "a.gpx");
  await fireEvent.change(screen.getByLabelText("Or open a GPX file"), {
    target: { files: [file] },
  });
  expect(await screen.findByRole("heading", { name: "My day" })).toBeTruthy();
  expect(JSON.stringify(asked)).not.toContain("My day"); // The name stays in the browser.
  await fireEvent.click(screen.getByRole("button", { name: "Change times" }));
  expect(screen.getByText(/For your ride “My day”/)).toBeTruthy();
  await fireEvent.click(screen.getByRole("button", { name: "Update your ride" }));
  await vi.waitFor(() => expect(sent("/api/rides")).toHaveLength(2));
  await fireEvent.click(await screen.findByRole("button", { name: "Share" }));
  await vi.waitFor(() => expect(sent("/api/shared-stops")).not.toHaveLength(0));
  expect(sent("/api/shared-stops")[0].private).toEqual([
    { lon: 8.54, lat: 47.38 },
    { lon: 8.54, lat: 47.38 },
  ]);
});

test("FR5: after an opened round trip, a tap on the map sets the start again", async () => {
  answerOwnRides();
  const round = [START, [8.85, 46.87], START];
  answers["/api/tracks"] = () => Response.json({ stops: round, missed_metres: 0 });
  render(App);
  /** The field that gets a tap on the map says so. */
  const target = () => screen.getByText("Or tap the map.").id;
  await chooseZurich();
  await fireEvent.click(screen.getByRole("radio", { name: "A to B" }));
  expect(target()).toBe("destination-help"); // The start is there already.
  const points = round.map(([lon, lat]) => `<trkpt lat="${lat}" lon="${lon}"/>`);
  const file = new File([`<gpx><trk>${points.join("")}</trk></gpx>`], "a.gpx");
  await fireEvent.change(screen.getByLabelText("Or open a GPX file"), {
    target: { files: [file] },
  });
  await fireEvent.click(await screen.findByRole("button", { name: "Change times" }));
  await fireEvent.click(screen.getByRole("button", { name: "Find rides instead" }));
  expect(screen.getByRole<HTMLInputElement>("radio", { name: "Round trip" }).checked).toBe(true);
  expect(target()).toBe("start-help");
});

test("FR27, QR19: while sharing, only the title, the facts, and the panel are there", async () => {
  answers["/api/suggestions"] = () => Response.json(NONE);
  const ice = [{ ...LOOP.forecast.parts[0]!, ice: true }];
  const made = { ...MADE, forecast: { ...MADE.forecast, parts: ice } };
  answerOwnRides(made);
  answers["/api/generated"] = () => Response.json({ ...FOUND, loops: [made] });
  await findLoops();
  await openLoop();
  await screen.findByRole("button", { name: "Navigate" });
  expect(screen.getByText("Ice possible.")).toBeTruthy();
  await fireEvent.click(screen.getByRole("button", { name: "Share" }));
  expect(screen.getByRole("heading", { name: "Round trip over Ricken" })).toBeTruthy();
  expect(screen.getByText("Best start")).toBeTruthy();
  expect(screen.queryByText("Ice possible.")).toBeNull();
  for (const name of ["Navigate", "Save on this device", "Edit waypoints", "Share"])
    expect(screen.queryByRole("button", { name })).toBeNull();
  expect(screen.getByLabelText<HTMLInputElement>("Name that others see").value).toBe("Ricken");
  expect(document.body.textContent).toContain("Your own start is never shared.");
  // Hidden or not, all of them have to be confirmed.
  const copy = screen.getByRole<HTMLButtonElement>("button", { name: "Copy link" });
  await vi.waitFor(() => expect(copy.disabled).toBe(false));
  await fireEvent.click(copy);
  expect(text(screen.getByRole("dialog"))).toContain("Ice possible");
  await fireEvent.click(screen.getByRole("button", { name: "Close" }));
  await vi.waitFor(() => expect(document.activeElement?.id).toBe("share"));
  expect(screen.getByText("Ice possible.")).toBeTruthy();
});

test("QR19: a missing or old list of closed roads is confirmed before sharing", async () => {
  vi.useFakeTimers({ toFake: ["Date"], now: Date.parse("2026-12-28T10:10+01:00") });
  answerOwnRides();
  const rides = answers["/api/rides"]!;
  let checked: string | null = null;
  answers["/api/rides"] = async (body, url) =>
    Response.json({ ...(await (await rides(body, url)).json()), closures_checked: checked });
  await findLoops();
  await openLoop();
  for (const [time, title] of [
    [null, "No list of closed roads"],
    ["2026-12-20T08:00:00Z", "Old list of closed roads"],
  ] as const) {
    checked = time;
    await fireEvent.click(await screen.findByRole("button", { name: "Share" }));
    for (const name of ["Copy link", "Save shared GPX", "Google Maps"]) {
      const button = await screen.findByRole<HTMLButtonElement>("button", { name });
      await vi.waitFor(() => expect(button.disabled).toBe(false));
      await fireEvent.click(button);
      expect(text(await screen.findByRole("dialog"))).toContain(title);
      await fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    }
    await fireEvent.click(screen.getByRole("button", { name: "Close" }));
  }
});

test("Gate 4, FR35: no shared link or file contains the start", async () => {
  const saved = watchSaving();
  const copied: string[] = [];
  vi.stubGlobal("navigator", {
    clipboard: { writeText: async (value: string) => void copied.push(value) },
  });
  answerOwnRides();
  await findLoops();
  await openLoop();
  await fireEvent.click(await screen.findByRole("button", { name: "Share" }));
  expect(await screen.findByRole("radio", { name: /Shell, 31.0 km/, checked: true })).toBeTruthy();
  expect(screen.getByRole("radio", { name: /Avia, 1.2 km$/ })).toBeTruthy();
  const time = await screen.findByLabelText<HTMLInputElement>("Leave the meeting point at");
  expect(time.value).toBe("11:10"); // 10:30 and 40 minutes.
  expect(text(screen.getByText(/leave your start by/))).toContain("10:30");
  await vi.waitFor(() =>
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Copy link" }).disabled).toBe(
      false,
    ),
  );
  expect(sent("/api/rides").at(-1)).toMatchObject({ leave: "11:10", back: null });

  await fireEvent.click(screen.getByRole("button", { name: "Copy link" }));
  expect(copied).toEqual([]); // The unknown pass has to be confirmed first (QR19).
  expect(screen.getByRole("dialog", { name: "Before you share this ride" })).toBeTruthy();
  await fireEvent.click(screen.getByRole("button", { name: "I understand, share it" }));
  await vi.waitFor(() => expect(copied).toHaveLength(1));
  await fireEvent.click(screen.getByRole("button", { name: "Save shared GPX" }));
  await fireEvent.click(screen.getByRole("button", { name: "I understand, share it" }));

  const shared = fromLink(new URL(copied[0]!).hash);
  expect(shared).toMatchObject({ name: "Klausen", meeting: "Shell", time: "11:10", end: null });
  expect(shared.stops).toEqual(SHARED_LINE);
  const content = await new Promise<string>((done) => {
    const reader = new FileReader();
    reader.onload = () => done(String(reader.result));
    reader.readAsText(saved[0]!);
  });
  expect(content.match(/<trkpt/g)).toHaveLength(3);
  for (const all of [JSON.stringify(shared), content]) {
    expect(all).not.toMatch(/8\.54|47\.38|Zürich/);
  }
});

test("FR27, FR35: the panel says what is missing before a ride can be shared", async () => {
  withChur();
  answerOwnRides();
  answers["/api/shared-stops"] = (body) => {
    const proposed = JSON.parse(body).meeting ? [] : [NEAR];
    return Response.json({ proposed, stops: SHARED_LINE, seconds_to_meeting: 600 });
  };
  answers["/api/generated"] = () => Response.json({ ...FOUND, loops: [DIRECT] });
  vi.stubGlobal("navigator", { share: async () => {} });
  render(App);
  await chooseZurich();
  await chooseDestination();
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  await openLoop();
  await fireEvent.click(await screen.findByRole("button", { name: "Share" }));
  const send = screen.getByRole<HTMLButtonElement>("button", { name: "Send link" });
  expect(send.className).toContain("primary");
  expect(screen.getByRole("button", { name: "Copy link" }).className).toContain("control");
  const missing = await screen.findByText("Choose where you meet and where the ride ends first.");
  expect(missing.getAttribute("role")).toBe("status");
  expect(send.disabled).toBe(true);
  // It is close to the start, so only the rider chooses it.
  const near = screen.getByRole<HTMLInputElement>("radio", { name: /Avia/ });
  expect(near.checked).toBe(false);
  await fireEvent.click(near);
  expect(missing.textContent).toBe("Choose where the ride ends first.");
  expect(document.body.textContent).toContain("once it knows both places");
  await fireEvent.input(screen.getByRole("combobox", { name: "Public end point" }), {
    target: { value: "Chur" },
  });
  await fireEvent.click(await screen.findByRole("option", { name: "Chur (GR)" }));
  await vi.waitFor(() => expect(send.disabled).toBe(false));
  expect(missing.textContent).toMatch(/^Others see: /);
});

test("FR28: a meeting point that is only reached after midnight is refused", async () => {
  answerOwnRides();
  const shared = answers["/api/shared-stops"]!;
  answers["/api/shared-stops"] = (body, url) =>
    JSON.parse(body).meeting
      ? Response.json({ proposed: [], stops: SHARED_LINE, seconds_to_meeting: 14 * 3600 })
      : shared(body, url);
  await findLoops();
  await openLoop();
  await fireEvent.click(await screen.findByRole("button", { name: "Share" }));
  expect((await screen.findByRole("alert")).textContent).toContain("on the next day");
});

const LINK: Shared = {
  name: "Sunday ride",
  meeting: "Shell",
  end: null,
  date: "2027-07-03",
  time: "10:15",
  breakMinutes: null,
  isFromLoop: true,
  roads: DEFAULT_ROADS,
  stops: SHARED_LINE,
};

test("FR50: Google gets the ride only after a notice, which says that the start is in it", async () => {
  const opened = vi.fn();
  vi.stubGlobal("open", opened);
  await findLoops();
  await openLoop();
  await navigate("Google Maps");
  const dialog = screen.getByRole("dialog", { name: "Before you open this ride in Google Maps" });
  expect(text(dialog)).toContain("Your start location");
  expect(text(dialog)).toContain("Google may choose other roads");
  expect(text(dialog)).toContain("Pass status unknown"); // QR19
  await fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(opened).not.toHaveBeenCalled();
  await navigate("Google Maps");
  await fireEvent.click(screen.getByRole("button", { name: "I understand, open it" }));
  expect(opened).toHaveBeenCalledExactlyOnceWith(
    expect.stringContaining("https://www.google.com/maps/dir/?api=1"),
    "_blank",
    "noopener,noreferrer",
  );
});

test("FR4, FR20, FR25, FR29: a ride has one row of buttons, Edit at its title, and Check at its end", async () => {
  answerOwnRides();
  const names = (within: string) =>
    [...document.querySelectorAll(`${within} > button`)].map((one) => text(one).trim());
  vi.useFakeTimers({ toFake: ["Date"], now: new Date(`${LINK.date}T06:00`) });
  await findLoops();
  await openLoop();
  expect(names(".ride .actions > .more")).toEqual(["Share", "Navigate", "Save"]);
  expect(names(".ride .actions")).toEqual([]);
  expect(names(".title")).toEqual(["Edit"]);
  await press("Edit waypoints");
  // Its place stays, so that the title doesn't get other lines.
  const edit = document.querySelector<HTMLButtonElement>(".title > button")!;
  expect(edit.disabled && edit.ariaHidden).toBe("true");
  cleanup();

  location.hash = new URL(toLink(LINK, "https://x.ch/")).hash;
  render(App);
  await screen.findByRole("button", { name: "Navigate" });
  expect(names(".ride .actions > .more")).toEqual(["Navigate", "Save"]);
  expect(document.querySelectorAll(".ride .actions .primary")).toHaveLength(1);
  expect(screen.getByRole("button", { name: "Navigate" }).className).toContain("primary");
  expect(names(".title")).toEqual([]);
  const check = screen.getByRole("button", { name: ON_THE_WAY }); // It is the day of the ride.
  expect(check.closest(".actions")).toBeNull();
  expect(isAfter(check, screen.getByText(/^Forecast/))).toBe(true);
  await fewer();
  expect(names(".ride .actions > .more")).toEqual(["Save as GPX", "Save"]);
});

test("FR18, FR50: a danger comes before the notice about Google, and a caution after it", async () => {
  withForecast({}, { ice: true, temperature: -2 });
  await findLoops();
  await openLoop();
  await navigate("Google Maps");
  expect(text(screen.getByRole("dialog"))).toMatch(
    /Ice possible.*Google gets this route.*Google may choose other roads.*Pass status unknown/,
  );
});

test("FR50: the notice also comes before a ride that has no warnings", async () => {
  const opened = vi.fn();
  vi.stubGlobal("open", opened);
  answers["/api/suggestions"] = () =>
    Response.json({ ...FOUND, loops: [{ ...LOOP, passes: [OPEN] }] });
  await findLoops();
  await openLoop();
  await navigate("Google Maps");
  expect(opened).not.toHaveBeenCalled();
  expect(text(screen.getByRole("dialog"))).toContain("Google gets this route");
});

test("FR50: with a meeting point, Google gets the ride from there on, without the start", async () => {
  const opened = vi.fn();
  vi.stubGlobal("open", opened);
  answerOwnRides();
  await findLoops();
  await openLoop();
  await fireEvent.click(await screen.findByRole("button", { name: "Share" }));
  const button = screen.getByRole<HTMLButtonElement>("button", { name: "Google Maps" });
  await vi.waitFor(() => expect(button.disabled).toBe(false));
  await fireEvent.click(button);
  expect(text(screen.getByRole("dialog"))).toContain("starts at the meeting point, Shell");
  await fireEvent.click(screen.getByRole("button", { name: "I understand, open it" }));
  expect(opened).toHaveBeenCalledOnce();
  expect(opened.mock.calls[0]![0]).not.toMatch(/8\.54|47\.38/);
});

test("FR27: a shared link shows the ride with its current forecast and warnings", async () => {
  answerOwnRides();
  location.hash = new URL(toLink(LINK, "https://x.ch/")).hash;
  render(App);
  expect(await screen.findByText(/^Dry[ ,]/)).toBeTruthy();
  expect(screen.getByRole("heading", { name: "Sunday ride" })).toBeTruthy();
  expect(text(screen.getByText("Meet at Shell").closest("p")!)).toContain(
    "3 Jul, leaving at 10:15",
  );
  expect(screen.getByText("Pass status unknown.")).toBeTruthy();
  expect(sent("/api/rides")[0]).toMatchObject({ date: "2027-07-03", leave: "10:15", back: null });
  expect(JSON.stringify(asked)).not.toContain("Sunday ride");
  await navigate("Google Maps");
  expect(text(screen.getByRole("dialog"))).toContain("starts at the meeting point, Shell"); // FR50
  await fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  await fireEvent.click(screen.getByRole("button", { name: "Plan your own ride" }));
  expect(location.hash).toBe("");
  expect(screen.getByRole("button", { name: "Find rides" })).toBeTruthy();
});

test("FR45: damaged and outdated links give a clear message", async () => {
  location.hash = "#ride=2.abc.def";
  render(App);
  expect((await screen.findByRole("alert")).textContent).toContain("This link is damaged");
  answers["/api/rides"] = () =>
    Response.json({ detail: "This departure time has already passed." }, { status: 422 });
  location.hash = new URL(toLink({ ...LINK, date: "2025-07-03" }, "https://x.ch/")).hash;
  await fireEvent(window, new HashChangeEvent("hashchange"));
  await vi.waitFor(() => expect(screen.getByRole("alert").textContent).toContain("already passed"));
  location.hash = "";
});

test("QR18: after new times, the old loops can't come back under the new date", async () => {
  answerOwnRides();
  await findLoops();
  await openLoop();
  await fireEvent.click(await screen.findByRole("button", { name: "Edit waypoints" }));
  await fireEvent.click(screen.getByRole("button", { name: "Change times" }));
  await fireEvent.click(screen.getByRole("button", { name: "Update your ride" }));
  expect(await screen.findByRole("button", { name: "Find rides" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "All rides" })).toBeNull();
});

test("FR4: a late list doesn't close the editor, and an unchecked waypoint isn't kept", async () => {
  let arrive = () => {};
  answers["/api/suggestions"] = (body) =>
    JSON.parse(body).include_unknown
      ? new Promise((done) => (arrive = () => done(Response.json(FOUND))))
      : Response.json({ ...FOUND, unknown: [{ name: "B", passes: ["B"] }] });
  await findLoops();
  await fireEvent.click(await screen.findByRole("button", { name: INCLUDE }));
  await openLoop();
  await fireEvent.click(screen.getByRole("button", { name: "Edit waypoints" }));
  arrive();
  await new Promise((done) => setTimeout(done, 50));
  expect(screen.getByRole("heading", { name: "Waypoints" })).toBeTruthy();

  answers["/api/rides"] = () => new Promise(() => {});
  await fireEvent.click(screen.getByRole("button", { name: "2 Klausen" }));
  await fireEvent.click(screen.getByRole("button", { name: "Remove waypoint 2, Klausen" }));
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Share" }).disabled).toBe(true);
  await fireEvent.click(screen.getByRole("button", { name: "Change times" }));
  answerOwnRides();
  await fireEvent.click(screen.getByRole("button", { name: "Update your ride" }));
  await vi.waitFor(() => expect(sent("/api/rides").at(-1).stops).toHaveLength(4));
});

async function chooseDestination() {
  await fireEvent.click(screen.getByRole("radio", { name: "A to B" }));
  const field = screen.getByRole("combobox", { name: /Destination/ });
  await fireEvent.input(field, { target: { value: "Chur" } });
  await fireEvent.click(await screen.findByRole("option", { name: "Chur (GR)" }));
}

const DIRECT: Loop = { ...MADE, id: "direct", name: "Direct way" };

function withChur() {
  const town = { origin: "gazetteer", objectclass: "TLM_SIEDLUNGSNAME" };
  const attrs = { ...town, label: "<b>Chur</b> (GR) - Churwalden,Chur", lon: 9.53, lat: 46.85 };
  answers.SearchServer = () => Response.json({ results: [...PLACES.results, { attrs }] });
}

test("FR5: a destination gives rides that end there, not loops", async () => {
  withChur();
  answers["/api/generated"] = () => Response.json({ ...FOUND, loops: [DIRECT, MADE] });
  render(App);
  await chooseZurich();
  await chooseDestination();
  expect(screen.getByLabelText("There by")).toBeTruthy();
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  expect(await screen.findByRole("heading", { name: "2 rides fit your day" })).toBeTruthy();
  expect(sent("/api/suggestions")).toEqual([]);
  expect(sent("/api/generated")[0].end).toEqual({ lon: 9.53, lat: 46.85 });
  expect(screen.getByText(/Zürich \(ZH\) to Chur \(GR\)/)).toBeTruthy();
  // Changing it keeps the end.
  answers["/api/rides"] = () => Response.json({ ...FOUND, loops: [DIRECT] });
  await openLoop();
  expect(numbers()[1]).toMatch(/^There around \d\d:\d\d$/);
  await fireEvent.click(screen.getByRole("button", { name: "Edit waypoints" }));
  await fireEvent.click(screen.getByRole("button", { name: /^1 / }));
  await fireEvent.click(screen.getByRole("button", { name: /^Remove/ }));
  await vi.waitFor(() => expect(sent("/api/rides")).toHaveLength(1));
  expect(sent("/api/rides")[0].stops.at(-1)).toEqual({ lon: 9.53, lat: 46.85 });
});

test("FR5: the destination only shows for rides from A to B, and is needed there", async () => {
  render(App);
  await chooseZurich();
  expect(screen.queryByLabelText("Destination")).toBeNull();
  await fireEvent.click(screen.getByRole("radio", { name: "A to B" }));
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  expect(screen.getByRole("alert").textContent).toContain("Choose a destination");
  await vi.waitFor(() => expect(document.activeElement).toBe(screen.getByLabelText("Destination")));
  expect(asked.some(({ url }) => url.startsWith("/api/"))).toBe(false);
  // The place is forgotten with the way back to round trips.
  withChur();
  await chooseDestination();
  expect(screen.queryByText(/^Choose a destination/)).toBeNull();
  await fireEvent.click(screen.getByRole("radio", { name: "Round trip" }));
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  await screen.findByRole("heading", { name: "One ride fits your day" });
  expect(sent("/api/generated")[0].end ?? null).toBeNull();
});

test("FR5: says how long the direct way takes if it doesn't fit", async () => {
  withChur();
  const shortest = { name: "Direct way", riding_seconds: 7 * 3600, break_seconds: 3600 };
  answers["/api/generated"] = () => Response.json({ ...NONE, shortest, available: 1 });
  render(App);
  await chooseZurich();
  await chooseDestination();
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  expect(await screen.findByRole("heading", { name: "No ride fits your day" })).toBeTruthy();
  expect(screen.getByText(/direct way takes 7 h of riding and 1 h of breaks/)).toBeTruthy();
});

test("FR6, FR17: the roads and limits of the rider are sent with every search", async () => {
  render(App);
  await chooseZurich();
  expect(screen.getByText("breaks every 1.5 h, no rain")).toBeTruthy();
  await fireEvent.change(screen.getByLabelText("Curves"), { target: { value: "direct" } });
  await fireEvent.click(screen.getByLabelText("Motorways"));
  await fireEvent.click(screen.getByLabelText("Toll roads"));
  await fireEvent.click(screen.getByLabelText("Unpaved roads"));
  for (const [label, index] of [
    ["Most rain", 2],
    ["Coldest", 3],
    ["Strongest gusts", 2],
    ["Show first", 1],
  ] as const) {
    const select = screen.getByLabelText<HTMLSelectElement>(label);
    select.selectedIndex = index;
    await fireEvent.change(select);
  }
  expect(
    screen.getByText(
      "breaks every 1.5 h, quickest way, motorways, no toll roads, unpaved roads, rain up to 0.5 mm/h, at least 15 °C, gusts up to 40 km/h, best roads first",
    ),
  ).toBeTruthy();
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  await screen.findByRole("heading", { name: "One ride fits your day" });
  for (const path of ["/api/suggestions", "/api/generated"]) {
    expect(sent(path)[0]).toMatchObject({
      roads: { curviness: "direct", motorways: true, tolls: false, unpaved: true },
      limits: { rain: 0.5, coldest: 15, gusts: 40, is_riding_first: true },
    });
  }
});

test("FR17: rain within the limits is never called dry, and every broken limit is named", async () => {
  withForecast({ outlook: "within" }, { rain: 0.4, rain_probability: 71 });
  await findLoops();
  expect(
    await screen.findByText(/Within your limits: rain from around 10:30, up to 0.4 mm\/h \(71%\)/),
  ).toBeTruthy();
  expect(screen.queryByText(/^Dry[ ,]/)).toBeNull();
});

test("FR17: cold and gusts over a limit are named, with the rain that is fine", async () => {
  withForecast(
    { outlook: "over", over: ["cold", "gusts"] },
    { rain: 0.4, rain_probability: 71, temperature: 8, gusts: 48 },
  );
  await findLoops();
  expect(
    await screen.findByText(
      /Over your limit: down to 8 °C; gusts up to 48 km\/h. Also rain from around 10:30/,
    ),
  ).toBeTruthy();
});

test("QR18: a forecast gets old 3 hours after it was last known to be the newest", async () => {
  const ago = (hours: number) => new Date(Date.now() - hours * 3600_000).toISOString();
  withForecast({ fetched: ago(7), checked: ago(2.9) });
  await findLoops();
  expect(await screen.findByText(/^Dry[ ,]/)).toBeTruthy();
  await openLoop();
  expect(screen.queryByText("Old forecast.")).toBeNull();
  const newest = text(screen.getByText(/· Clos/));
  expect(newest).toMatch(/^Forecast .*\d\d:\d\d, still the newest at .*\d\d:\d\d \(Open-Meteo\)/);
  const later = { ...LOOP, forecast: { ...FORECAST, fetched: ago(7), checked: ago(3.1) } };
  expect(aged({ ...FOUND, loops: [later] }, Date.now()).loops[0]!.forecast.is_old).toBe(true);
});

test("QR18: an old forecast within the limits is no longer within them", () => {
  const old = { ...LOOP, forecast: { ...FORECAST, outlook: "within" as const } };
  const found = aged({ ...FOUND, loops: [old] }, Date.parse(FORECAST.fetched!) + 4 * 3600_000);
  expect(found.loops[0]!.forecast).toMatchObject({ outlook: "unknown", rank: [1, 0, 0, 0] });
  const sunny = { ...LOOP, forecast: { ...FORECAST, rank: [0, 0, 0, 0, -0.4, 0.5] } };
  const later = aged({ ...FOUND, loops: [sunny] }, Date.parse(FORECAST.fetched!) + 4 * 3600_000);
  expect(later.loops[0]!.forecast.rank).toEqual([1, 0, 0, 0, 0.5, 0.5]);
});

test("QR18: without rain, only gaps make the rain unknown, not another limit", async () => {
  withForecast({ outlook: "over", over: ["cold"] }, { temperature: 2 });
  await findLoops();
  await screen.findByRole("slider", { name: "Place along the ride" });
  expect(cell("Rain")).toBe("0.0 mm/h (up to 10%)");
  expect(cell("Temp")).toBe("2 to 12 °C");
});

const TODAY = new Date();
const inDays = (days: number) => {
  const day = new Date(TODAY.getFullYear(), TODAY.getMonth(), TODAY.getDate() + days);
  return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}`;
};
const outlookOn = (days: number, more = {}) => ({
  date: inDays(days),
  outlook: "dry",
  departure: `${inDays(days)}T09:00:00Z`,
  is_closed: false,
  warnings: [],
  ...more,
});

/** The day for which it was planned is over. */
function endSaved() {
  const rides = JSON.parse(localStorage.getItem("dryline-rides")!);
  for (const { found } of rides) found.loops[0].forecast.back = `${inDays(-1)}T12:00:00Z`;
  localStorage.setItem("dryline-rides", JSON.stringify(rides));
}

/** Finds a loop, saves it, and opens the app again. */
async function saveAndReturn() {
  answers["/api/days"] = () => Response.json([]);
  await findLoops();
  await openLoop();
  await fireEvent.click(await screen.findByRole("button", { name: "Save on this device" }));
  await screen.findByText(/^Saved, but the map/); // jsdom has no service worker.
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Saved" }).disabled).toBe(true);
  cleanup();
  asked = [];
}

test("FR29, FR46: a saved ride opens without a network, with its age and its warnings", async () => {
  await saveAndReturn();
  answers["/api/rides"] = answers["/api/days"] = () => Promise.reject(new TypeError("offline"));
  render(App);
  await fireEvent.click(screen.getByRole("button", { name: /^Klausen 200 km/ }));
  expect(await screen.findByRole("heading", { name: "Klausen" })).toBeTruthy();
  expect(await screen.findByText(/This is how the ride was on/)).toBeTruthy();
  // As any other ride, with what is old and its warnings first, until the rider edits it.
  const waypoints = () => screen.queryByRole("heading", { name: "Waypoints" });
  expect(waypoints()).toBeNull();
  expect(screen.getByText("Pass status unknown.")).toBeTruthy();
  expect((await screen.findByRole("alert")).textContent).toContain("can't be reached");
  await fireEvent.click(screen.getByRole("button", { name: "Edit waypoints" }));
  expect(waypoints()).toBeTruthy();
  const old = screen.getByText(/This is how the ride was on/);
  expect(waypoints()!.compareDocumentPosition(old)).toBe(Node.DOCUMENT_POSITION_PRECEDING);
});

test("FR30: only the saved ride that is opened is checked on the next days, and each can be chosen", async () => {
  await saveAndReturn();
  endSaved();
  const looks = [
    { outlook: "over", over: ["rain"] },
    { warnings: ["ice"] },
    { is_closed: true },
    { outlook: "unknown" },
    { outlook: "within" },
  ];
  // In the evening, the days begin tomorrow.
  answers["/api/days"] = (body) =>
    Response.json(
      JSON.parse(body).days.map((date: string, i: number) => ({ ...outlookOn(i, looks[i]), date })),
    );
  answers["/api/rides"] = () => Response.json(FOUND);
  render(App);
  await new Promise((done) => setTimeout(done, 50));
  expect(sent("/api/days")).toHaveLength(0);
  const before = localStorage.getItem("dryline-rides");
  await fireEvent.click(screen.getByRole("button", { name: /^Klausen 200 km/ }));
  const group = await screen.findByRole("group", { name: "This ride on each day" });
  const days = () => within(group).getAllByRole("button").map(text);
  await vi.waitFor(() => expect(days()[0]).toMatch(/Rain/));
  ["Rain", "Ice possible", "Closed", "Unknown", "Within limits"].forEach((word, i) =>
    expect(days()[i]).toContain(word),
  );
  expect(sent("/api/days")).toHaveLength(1);
  // The day of the ride is over, so it is calculated for the next one, but not kept for it.
  await vi.waitFor(() => expect(screen.queryByText(/This is how the ride was/)).toBeNull());
  expect([inDays(0), inDays(1)]).toContain(sent("/api/rides")[0].date);
  expect(localStorage.getItem("dryline-rides")).toBe(before);
  const last = within(group).getAllByRole("button")[4]!;
  await fireEvent.click(last);
  await vi.waitFor(() => expect(last.getAttribute("aria-pressed")).toBe("true"));
  expect(sent("/api/rides")[1].date).toBe(sent("/api/days")[0].days[4]);
  expect(sent("/api/days")).toHaveLength(1);
  await vi.waitFor(() => expect(loadRides()[0]!.plan!.ride.date).toBe(sent("/api/rides")[1].date));
});

test("FR30, QR18: without an answer, the days of a saved ride are unknown", async () => {
  await saveAndReturn();
  endSaved();
  answers["/api/days"] = () => Promise.reject(new TypeError("offline"));
  render(App);
  await fireEvent.click(screen.getByRole("button", { name: /^Klausen 200 km/ }));
  const group = await screen.findByRole("group", { name: "This ride on each day" });
  await vi.waitFor(() => expect(within(group).getAllByText("Unknown")).toHaveLength(5));
});

test("FR30, FR46: without a network, a tap on a day changes nothing, and it can be tried again", async () => {
  await saveAndReturn();
  endSaved();
  const rides = JSON.parse(localStorage.getItem("dryline-rides")!);
  for (const { plan } of rides) plan.ride.date = inDays(-1);
  localStorage.setItem("dryline-rides", JSON.stringify(rides));
  answers["/api/days"] = answers["/api/rides"] = () => Promise.reject(new TypeError("offline"));
  render(App);
  await fireEvent.click(screen.getByRole("button", { name: /^Klausen 200 km/ }));
  const group = await screen.findByRole("group", { name: "This ride on each day" });
  const days = () => within(group).getAllByRole<HTMLButtonElement>("button");
  await vi.waitFor(() => expect(days()[2]!.disabled).toBe(false));
  await vi.waitFor(() => expect(sent("/api/rides")).toHaveLength(1));
  const chosen = days().findIndex((day) => day.ariaPressed === "true");
  expect(chosen).toBeGreaterThanOrEqual(0);
  await fireEvent.click(days()[2]!);
  await vi.waitFor(() => expect(sent("/api/rides")).toHaveLength(2));
  await vi.waitFor(() => expect(document.querySelector("[aria-busy=true]")).toBeNull());
  expect(group.isConnected).toBe(true);
  expect(
    days()
      .map((day) => day.ariaPressed === "true")
      .indexOf(true),
  ).toBe(chosen);
  expect(screen.getByText(/This is how the ride was/)).toBeTruthy();
});

test("FR30: beyond the forecast, a saved ride can be moved to the next days once they are known", async () => {
  await saveAndReturn();
  const rides = JSON.parse(localStorage.getItem("dryline-rides")!);
  for (const { plan, found } of rides) {
    plan.ride.date = inDays(20);
    found.loops[0].forecast.departure = `${inDays(20)}T09:00:00Z`;
    found.loops[0].forecast.back = `${inDays(20)}T15:00:00Z`;
  }
  localStorage.setItem("dryline-rides", JSON.stringify(rides));
  let answer = () => {};
  answers["/api/days"] = () =>
    new Promise((done) => {
      answer = () => done(Response.json([0, 1, 2, 3, 4, 5].map((day) => outlookOn(day))));
    });
  answers["/api/rides"] = () => Response.json(FOUND);
  render(App);
  await fireEvent.click(screen.getByRole("button", { name: /^Klausen 200 km/ }));
  await vi.waitFor(() => expect(sent("/api/rides")).toHaveLength(1));
  await vi.waitFor(() => expect(screen.queryByText(/This is how the ride was/)).toBeNull());
  const waiting = screen.getByRole("button", { name: "Checking the next 5 days…" });
  expect(waiting.ariaDisabled).toBe("true");
  answer();
  await press("Show the next 5 days");
  const first = sent("/api/days")[0].days[0];
  await vi.waitFor(() => expect(sent("/api/rides").at(-1).date).toBe(first));
  await vi.waitFor(() => expect(document.activeElement?.id).toBe(`day-${first}`));
});

test("FR4, QR6: a saved ride that is calculated again says only what is really new", async () => {
  await saveAndReturn();
  const passes = [{ ...LOOP.passes[0]!, name: "Pragel" }, ...LOOP.passes];
  answers["/api/rides"] = () => Response.json({ ...FOUND, loops: [{ ...LOOP, passes }] });
  render(App);
  await fireEvent.click(screen.getByRole("button", { name: /^Klausen 200 km/ }));
  const news = await screen.findByText(/^Calculated again\. /);
  expect(news.textContent).toBe("Calculated again. New warnings: Pass status unknown, Pragel.");
});

test("FR29: a ride and then everything can be deleted, after asking once", async () => {
  await saveAndReturn();
  render(App);
  expect(screen.getByRole("region", { name: "Your rides" })).toBeTruthy();
  await fireEvent.click(screen.getByRole("button", { name: "Delete everything", hidden: true }));
  expect(localStorage.getItem("dryline-rides")).toContain("Klausen");
  await fireEvent.click(screen.getByRole("button", { name: "Yes, delete it all", hidden: true }));
  expect(localStorage).toHaveLength(0);
  expect(screen.queryByRole("region", { name: "Your rides" })).toBeNull();
});

test("FR1, FR29: the settings and the start are there again the next time, but not the times", async () => {
  vi.useFakeTimers({ toFake: ["Date"], now: Date.parse("2026-12-28T10:10+01:00") });
  localStorage.setItem("dryline-preferences", '{"leave":"07:15","back":"12:00","riding":300}');
  const value = (label: string) => screen.getByLabelText<HTMLInputElement>(label).value;
  const all = () => ["Date", "Leave at", "Back by", "Ride at most"].map(value);
  render(App);
  expect(all()).toEqual(["2026-12-28", "11:00", "16:30", "300"]); // Without the times of before
  await chooseZurich();
  await fireEvent.input(screen.getByLabelText("Leave at"), { target: { value: "07:15" } });
  await fireEvent.input(screen.getByLabelText("Ride at most"), { target: { value: "240" } });
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  await screen.findByRole("heading", { name: "One ride fits your day" });
  cleanup();
  render(App);
  expect(all()).toEqual(["2026-12-28", "11:00", "16:30", "240"]);
  expect(startField().value).toContain("Zürich");
  expect(sent("/api/suggestions")).toHaveLength(1); // Nothing is asked before the rider searches.
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  await vi.waitFor(() => expect(sent("/api/suggestions")).toHaveLength(2));
  expect(sent("/api/suggestions")[1].start).toEqual({ lon: 8.54, lat: 47.38 });
  await fireEvent.click(await screen.findByRole("button", { name: "Change" }));
  await fireEvent.click(screen.getByRole("button", { name: "Delete everything", hidden: true }));
  await fireEvent.click(screen.getByRole("button", { name: "Yes, delete it all", hidden: true }));
  expect(startField().value).toBe("");
  expect(JSON.stringify(localStorage)).not.toContain("Zürich");
});

const startField = () => screen.getByRole<HTMLInputElement>("combobox", { name: "Start" });

test.each(['{"name":"Home"}', '{"name":"Home","position":[8.5,"x"]}', '"Home"', "{", "null"])(
  "FR29: a damaged start leaves the field empty: %s",
  (kept) => {
    localStorage.setItem("dryline-start", kept);
    render(App);
    expect(document.body.textContent).toContain("Dryline"); // It starts
    expect(document.querySelector<HTMLInputElement>("#start")!.value).toBe("");
  },
);

test("FR29: only the start of the rider's own search is kept, and a copy brings it back", async () => {
  localStorage.clear();
  render(App);
  await fireEvent.click(screen.getByRole("button", { name: "See an example from Zürich" }));
  await screen.findByRole("heading", { name: "One ride fits your day" });
  await fireEvent.click(screen.getByRole("button", { name: "Change" }));
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  await vi.waitFor(() => expect(sent("/api/suggestions")).toHaveLength(2));
  expect(localStorage.getItem("dryline-start")).toBeNull();

  // Where the device was, which is another place by the next visit
  keepStart({ name: "Your location", position: [8.5, 47.3] });
  expect(loadStart()).toEqual({ name: "Your last location", position: [8.5, 47.3] });
  const copy = everything();
  keepStart({ name: "Elsewhere", position: [7.5, 47.2] });
  cleanup();
  render(App);
  expect(document.querySelector<HTMLInputElement>("#start")!.value).toBe("Elsewhere");
  await load(copy);
  await screen.findByText(/^Added 0 rides/);
  expect(document.querySelector<HTMLInputElement>("#start")!.value).toBe("Your last location");
  const { start, ...older } = JSON.parse(copy);
  expect(start.name).toBe("Your last location");
  await load(JSON.stringify(older));
  await vi.waitFor(() => expect(screen.getByText(/^Added 0 rides/)).toBeTruthy());
  expect(loadStart()?.name).toBe("Your last location");
});

const STATIONS: Loop["places"] = [
  {
    kind: "fuel",
    name: "Agip",
    lon: 8.6,
    lat: 47.3,
    metres: 20_000,
    opening_hours: "24/7",
    is_open: true,
  },
  {
    kind: "picnic_site",
    name: "Picnic site",
    lon: 8.7,
    lat: 47.1,
    metres: 60_000,
    opening_hours: null,
    is_open: null,
  },
  {
    kind: "fuel",
    name: "Avia",
    lon: 8.8,
    lat: 46.9,
    metres: 90_000,
    opening_hours: null,
    is_open: null,
  },
];
const withFuel = (fuel: Loop["fuel"]) =>
  Response.json({ ...FOUND, loops: [{ ...LOOP, places: STATIONS, fuel }] });

test("FR8, FR9, FR10: with the range of the bike, the ride says where to fill up", async () => {
  answers["/api/suggestions"] = () => withFuel({ stops: [2], gaps: [] });
  render(App);
  await chooseZurich();
  await fireEvent.input(screen.getByLabelText("With a full tank, km"), {
    target: { value: "200" },
  });
  await fireEvent.input(screen.getByLabelText("At the start, km"), { target: { value: "120" } });
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  await openLoop();
  await screen.findByRole("heading", { name: "Fill up here" });
  const sent = JSON.parse(asked.find(({ url }) => url === "/api/suggestions")!.body);
  expect(sent.fuel).toEqual({ full_km: 200, remaining_km: 120, reserve: 0.2 });
  expect(document.body.textContent).toMatch(/Avia, after 90 km\s+Opening hours unknown/);
  const all = text(screen.getByRole("region", { name: "Fuel stations and rest stops" }));
  expect(all).toContain("Agip. Fuel station. After 20 km. Open when you get there (24/7)");
  expect(all).toContain("Picnic site. After 60 km");
  expect(document.querySelector(".ride")!.textContent).not.toMatch(/Agip|Picnic/); // Only there (#293)
  // On the map without asking for them.
  expect(
    screen.getByRole("button", { name: /^Fuel and rest stops \(\d\)$/, pressed: true }),
  ).toBeTruthy();

  cleanup();
  render(App);
  // The bike stays the same, but not what is in its tank.
  expect(screen.getByLabelText<HTMLInputElement>("With a full tank, km").value).toBe("200");
  expect(screen.getByLabelText<HTMLInputElement>("At the start, km").value).toBe("");
});

test("FR8: without a range, the map shows fuel stations and rest stops only on request", async () => {
  const { loops } = await withFuel({ stops: [2], gaps: [] }).json();
  answers["/api/suggestions"] = () =>
    Response.json({ ...FOUND, loops: [{ ...loops[0], fuel: null }] });
  await findLoops();
  const places = await screen.findByRole("button", { name: /^Fuel and rest/, pressed: false });
  await fireEvent.click(places);
  expect(places.getAttribute("aria-pressed")).toBe("true");
});

test("QR17, QR21: on a phone, the map only opens when the rider asks for it", async () => {
  isDesktop = false;
  render(App);
  const map = () => screen.queryByRole("region", { name: /^Map of/ });
  const isOpen = () => document.querySelector(".view")!.classList.contains("open");
  expect(map()).toBeNull(); // It isn't even loaded.
  const button = screen.getByRole("button", { name: /^Map/ });
  await fireEvent.click(button);
  expect(isOpen()).toBe(true);
  expect(map()).toBeTruthy();
  expect(document.querySelector<HTMLElement>(".side")!.inert).toBe(true);
  expect(screen.getByText("Tap to pick the start")).toBeTruthy();
  await vi.waitFor(() => expect(document.activeElement?.id).toBe("close-map"));
  const back = vi.spyOn(history, "back");
  const done = screen.getByRole("button", { name: "Done" });
  done.click();
  done.click(); // Would leave the app
  expect(back).toHaveBeenCalledTimes(1);
  back.mockRestore();
  await vi.waitFor(() => expect(isOpen()).toBe(false));
  await vi.waitFor(() => expect(document.activeElement).toBe(button));

  await chooseZurich();
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  await screen.findByRole("heading", { name: "One ride fits your day" });
  expect(screen.queryByRole("slider", { name: "Place along the ride" })).toBeNull();
  await fireEvent.click(screen.getByRole("button", { name: "Map & weather" }));
  expect(screen.getByRole("slider", { name: "Place along the ride" })).toBeTruthy();
  history.back(); // As with the button of the phone
  await vi.waitFor(() => expect(isOpen()).toBe(false));
  expect(screen.getByRole("heading", { name: "One ride fits your day" })).toBeTruthy();
});

test("FR18, FR22: a card names the worst warnings, and how many more there are", async () => {
  const forecast = {
    ...FORECAST,
    sunset: "2027-07-03T19:00:00Z",
    wet: { metres: 0, earliest: "2027-07-03T08:30:00Z" },
    parts: [{ ...PART, ice: true, strong_gusts: true }],
  };
  const passes = [{ name: "Klausen", status: "unknown", source: null, date: null, expires: null }];
  const loops = [{ ...LOOP, passes, forecast }];
  answers["/api/suggestions"] = () => Response.json({ ...FOUND, loops });
  await findLoops();
  await screen.findByRole("button", { name: /Details/ });
  const chips = [...document.querySelectorAll(".dangers > span")].map((one) => text(one).trim());
  expect(chips).toEqual([
    "Danger: Ice possible",
    "Danger: Strong gusts",
    "Unknown pass: Klausen",
    expect.stringMatching(/^\+[23] more$/),
  ]);
});

test("FR10: warns where no station is in reach", async () => {
  answers["/api/suggestions"] = () =>
    withFuel({ stops: [], gaps: [{ from_metres: 0, to_metres: 90_000 }] });
  await findLoops();
  await openLoop();
  await screen.findByText("Fuel may not last.");
  expect(document.body.textContent).toContain("from 0 to 90 km");
  expect(document.body.textContent).not.toContain("Your fuel is enough");
});

test("FR9: a range that can't be right is explained", async () => {
  render(App);
  await chooseZurich();
  const full = screen.getByLabelText("With a full tank, km");
  await fireEvent.input(full, { target: { value: "200" } });
  await fireEvent.input(screen.getByLabelText("At the start, km"), { target: { value: "210" } });
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  expect(screen.getByRole("alert").textContent).toContain("up to that of a full tank");
  await fireEvent.input(full, { target: { value: "0" } });
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  expect(screen.getByRole("alert").textContent).toContain("from 50 to 1,000 km");
  await fireEvent.input(full, { target: { value: "" } });
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  expect(screen.getByRole("alert").textContent).toContain("with a full tank too");
  expect(asked.some(({ url }) => url === "/api/suggestions")).toBe(false);
});

const radarFrom =
  (minutes: number, isOld = false) =>
  () =>
    Response.json({
      is_old: isOld,
      measured: new Date(Date.now() - minutes * 60_000).toISOString(),
      image: "data:image/png;base64,",
      corners: [],
      steps: [
        { from: 0.1, colour: "#a9c4e8" },
        { from: 10, colour: "#1b2a5c" },
      ],
    });

test("FR19, QR18: the radar says when it was measured, and when that is old", async () => {
  answers["/api/radar"] = radarFrom(5);
  render(App);
  expect(asked.some(({ url }) => url === "/api/radar")).toBe(false); // Only on request.
  await fireEvent.click(screen.getByRole("button", { name: "Rain" }));
  await screen.findByText(/^Rain: measured \d\d:\d\d\.$/);
  expect(document.body.textContent).toMatch(/0\.1.*10.*Unknown/);
  await new Promise((done) => setTimeout(done, 50));
  expect(asked.filter(({ url }) => url === "/api/radar")).toHaveLength(1);
  await fireEvent.click(screen.getByRole("button", { name: "Rain" }));
  expect(document.body.textContent).not.toContain("measured");

  answers["/api/radar"] = radarFrom(21);
  await fireEvent.click(screen.getByRole("button", { name: "Rain" }));
  await screen.findByText(/^Rain: old radar image, measured/);
  await fireEvent.click(screen.getByRole("button", { name: "Rain" }));

  answers["/api/radar"] = radarFrom(5, true); // The clock of the phone is behind.
  await fireEvent.click(screen.getByRole("button", { name: "Rain" }));
  await screen.findByText(/^Rain: old radar image, measured/);
});

test("QR9, QR18: without a current radar image, the app says so", async () => {
  answers["/api/radar"] = () => new Response(null, { status: 503 });
  render(App);
  await fireEvent.click(screen.getByRole("button", { name: "Rain" }));
  await screen.findByText("Rain: the radar isn't available right now.");
  await fireEvent.click(screen.getByRole("button", { name: "Rain" }));
  answers["/api/radar"] = radarFrom(61);
  await fireEvent.click(screen.getByRole("button", { name: "Rain" }));
  await screen.findByText("Rain: the radar isn't available right now.");
});

const THIS_DAY = isoDate(new Date());
const today = (time: string) => new Date(`${THIS_DAY}T${time}`).toISOString();
const partOf = (from: string, to: string, part: Partial<Part> = {}): Part => ({
  ...PART,
  earliest: today(from),
  latest: today(to),
  ...part,
});
const FRESH: Forecast = {
  ...FORECAST,
  departure: today("10:00"),
  back: today("14:00"),
  fetched: today("09:30"),
  parts: [
    partOf("10:00", "12:00", { to_metres: 70_000 }),
    partOf("12:00", "14:00", { from_metres: 70_000, to_metres: 120_000 }),
  ],
};
const PASS = { ...OPEN, lon: 8.85, lat: 46.87, date: THIS_DAY, expires: THIS_DAY };
/** The rest of the ride, without anything to worry about. */
const GOOD: Loop = { ...LOOP, id: "own", metres: 120_000, passes: [PASS], forecast: FRESH };
const STORMY: Loop = {
  ...GOOD,
  forecast: {
    ...FRESH,
    outlook: "over",
    over: ["rain"],
    rank: [2, 0, 1, 1, 0, 0],
    parts: [
      { ...FRESH.parts[0]!, rain: 4.2, least_rain: 4.2, rain_probability: 70, thunderstorm: true },
      FRESH.parts[1]!,
    ],
  },
};
const DRY_WAY: Loop = {
  ...GOOD,
  id: "direct",
  name: "Direct way",
  passes: [],
  metres: 60_000,
  riding_seconds: 1.5 * 3600,
  forecast: { ...FRESH, back: today("11:30"), rank: [0, 0, 0, 0, 0, 0] },
};
const PLANNED: Loop = {
  ...GOOD,
  metres: 200_000,
  forecast: { ...FRESH, departure: today("08:30"), back: today("15:00") },
};
const HERE = (done: PositionCallback) =>
  done({ coords: { longitude: 8.75, latitude: 47.034 } } as GeolocationPosition);
const ON_THE_WAY = "On the way? Check from here";
const CHECK = "Check from here";
const tripTitle = () => document.getElementById("trip-title")?.textContent;
const ways = () =>
  screen.queryAllByRole("radio", { name: /home/ }).map((one) => text(one.parentElement!));

/** At 10:00, the rider is on the way to the Klausen, on a ride that began at 08:30. Answers for the
 * rest of it leaving now, leaving later, and other ways. */
function answerOnTheWay(now: Loop, later: Loop = now, made: Loop[] = [], more: object = {}) {
  answers["/api/suggestions"] = () => Response.json({ ...FOUND, loops: [PLANNED] });
  answers["/api/rides"] = (body) =>
    Response.json({
      ...FOUND,
      closures_checked: today("09:55"),
      loops: [JSON.parse(body).back ? later : now],
    });
  answers["/api/generated"] = (body) =>
    Response.json(JSON.parse(body).end ? { ...FOUND, loops: made, ...more } : NONE);
}

async function openTrip(getCurrentPosition: unknown = HERE) {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date(`${THIS_DAY}T10:00`) });
  vi.stubGlobal("navigator", { onLine: true, geolocation: { getCurrentPosition } });
  render(App);
  await chooseZurich();
  await fireEvent.input(screen.getByLabelText("Date"), { target: { value: THIS_DAY } });
  await fireEvent.input(screen.getByLabelText("Back by"), { target: { value: "17:00" } });
  await press("Find rides");
  await openLoop();
  await press(ON_THE_WAY);
  await vi.waitFor(() => expect(tripTitle()).toBe("Check the weather before you go on"));
}

async function check(name = CHECK) {
  await press(name);
  await vi.waitFor(() =>
    expect(document.querySelector("[aria-labelledby=trip-title]")!.getAttribute("aria-busy")).toBe(
      "false",
    ),
  );
  expect(document.activeElement?.id).toBe("trip-title"); // Also after an error (QR6)
}

test("FR20, QR21: at a stop with a storm ahead, the best of three ways is chosen", async () => {
  const later = {
    ...GOOD,
    forecast: {
      ...FRESH,
      departure: today("12:30"),
      back: today("16:30"),
      rank: [0, 0, 1, 0, 0, 0],
    },
  };
  answerOnTheWay(STORMY, later, [DRY_WAY, { ...STORMY, id: "generated-0" }], {
    avoids_unknown: true,
  });
  await openTrip();
  expect(sent("/api/rides")).toHaveLength(0); // Nothing is read or asked for before the rider wants it.
  await check();
  expect(tripTitle()).toBe("Thunderstorm on the Klausen around 10:00");
  expect(
    screen.getByText(/^There is something better.*unknown status are left out\.$/),
  ).toBeTruthy();
  expect(ways()).toHaveLength(3);
  expect(ways()[0]).toMatch(/Shorter, the direct way home 11:30 Dry,.*1 h 30 min of riding/);
  expect(ways()[1]).toMatch(/Wait until 12:30 home 16:30 Dry/);
  expect(ways()[2]).toMatch(/As planned home 14:00 Over your limit.*Thunderstorm possible/);
  expect(screen.getByRole<HTMLInputElement>("radio", { name: /direct way/ }).checked).toBe(true);

  const [now, wait] = sent("/api/rides");
  // Einsiedeln is behind the rider, and the Klausen and the way home are still ahead.
  expect(now.stops.map(({ lon }: { lon: number }) => lon)).toEqual([8.75, 8.85, 8.54]);
  expect(now.back).toBeNull(); // Leaving right now
  expect(wait.back).toBe("17:00");
  expect(now.limits.is_riding_first).toBe(false); // A danger counts before the fun.
  const made = sent("/api/generated").at(-1);
  expect(made).toMatchObject({ start: { lon: 8.75 }, end: { lon: 8.54 }, include_unknown: false });
  expect(made.fuel).toBeNull();

  // Waiting needs no navigation, and the way as planned brings its warnings along (QR19).
  await fireEvent.click(screen.getByRole("radio", { name: /Wait until/ }));
  expect(screen.getByText("Check again before you leave at 12:30.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: /^(Take|Go on)/ })).toBeNull();
  await fireEvent.click(screen.getByRole("radio", { name: /As planned/ }));
  await press("Go on as planned");
  await vi.waitFor(() => expect(document.activeElement?.textContent).toContain("GPX file"));
  const saved = watchSaving();
  await press("Save GPX file");
  await screen.findByRole("heading", { name: /^Before you save this ride/ });
  expect(saved).toHaveLength(0);
  await press("I understand, save it");
  expect(saved).toHaveLength(1);

  await press("Whole ride");
  await screen.findByRole("heading", { name: "Klausen" }); // Where the rider was before.
  await vi.waitFor(() => expect(document.activeElement?.id).toBe("loop-title"));
});

test("FR20, FR52: in the simple view, the way on can be opened in Google Maps too", async () => {
  localStorage.setItem("dryline-view", '"simple"');
  answerOnTheWay(STORMY, STORMY, [DRY_WAY]);
  await openTrip();
  await check();
  expect(screen.queryByRole("button", { name: /Google/ })).toBeNull();
  await press("Take the shorter way");
  await press("Google Maps");
  const notice = (await screen.findByText("Google gets this route.")).closest("p")!;
  expect(notice.textContent).toContain("where you are now");
  expect(notice.textContent).not.toContain("Share"); // It isn't on this screen (FR50).
  await press("Cancel");
  await press("Choose another way");
  await vi.waitFor(() => expect(document.activeElement?.textContent).toBe("Take the shorter way"));
});

test("FR20: a dry rest of the ride needs no choice, and says what comes next", async () => {
  const station = { kind: "fuel" as const, lon: 8.8, lat: 46.9, opening_hours: null };
  const places = [
    { ...station, name: "Shut", metres: 20_000, is_open: false },
    { ...station, name: "Shell", metres: 90_000, is_open: null },
  ];
  answerOnTheWay({ ...GOOD, places });
  await openTrip();
  await check();
  expect(tripTitle()).toBe("Dry all the way home");
  expect(screen.getByText(/^Up to 10% chance of rain\..*Stay on your ride\.$/)).toBeTruthy();
  expect(ways()).toEqual([]);
  expect(screen.queryByRole("button", { name: /^(Take|Go on|Check from)/ })).toBeNull();
  // The rest can be opened in a navigation app all the same.
  expect(screen.getByRole("button", { name: "Open in navigation" }).className).toBe("control");
  await press("Open in navigation");
  expect(screen.getByRole("button", { name: "Save GPX file" })).toBeTruthy();
  expect(screen.getByRole("button", { name: "Google Maps" })).toBeTruthy();
  const next = [...document.querySelectorAll("[aria-labelledby=next-title] li")].map(text);
  expect(next).toHaveLength(3);
  expect(next[0]).toMatch(/11:00 Klausen ?Open, as of .*Rain 0\.0 mm\/h \(10%\), 12 °C/);
  expect(next[1]).toMatch(/13:00 Fuel: Shell ?90 km from here ?Opening hours unknown/);
  expect(next[2]).toMatch(/14:00 Home/);
  expect(sent("/api/rides")).toHaveLength(1);
  expect(sent("/api/generated")).toHaveLength(1); // Only the one for the whole ride.
});

test("FR20, FR18: if nothing is better, the screen says so, with all warnings", async () => {
  answerOnTheWay(STORMY, STORMY, [{ ...STORMY, id: "direct", name: "Direct way" }]);
  await openTrip();
  await check();
  expect(screen.getByText(/^Dryline found nothing better/)).toBeTruthy();
  expect(ways()).toEqual([]);
  expect(screen.getByText("Thunderstorm possible.")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Go on as planned" })).toBeTruthy();
});

test("FR20, QR9: without an answer about other ways, the rest of the ride still counts", async () => {
  answerOnTheWay(STORMY);
  const all = answers["/api/generated"]!;
  answers["/api/generated"] = (body, url) =>
    JSON.parse(body).end ? Response.json({}, { status: 500 }) : all(body, url);
  await openTrip();
  await check();
  expect(tripTitle()).toMatch(/^Thunderstorm/);
  expect(screen.getByText(/Not all other ways could be checked\./)).toBeTruthy();
});

test("FR20, QR9, QR18: a failed check says why where the rider looks, and never dry", async () => {
  answerOnTheWay(GOOD);
  await openTrip();
  const works = answers["/api/rides"]!;
  answers["/api/rides"] = () => Promise.reject(new TypeError("offline"));
  await check();
  expect(tripTitle()).toBe("No connection, so the weather isn't known");
  expect(screen.getByText(/can't be reached/)).toBeTruthy();
  expect(screen.getByText("Klausen", { selector: ".name" })).toBeTruthy(); // Still from before
  answers["/api/rides"] = () => Response.json({ detail: "Too busy." }, { status: 503 });
  await check("Try again");
  expect(tripTitle()).toBe("The check didn't work, so the weather isn't known");
  expect(screen.getByText(/Too busy\./)).toBeTruthy();
  answers["/api/rides"] = works;
  await check("Try again");
  expect(tripTitle()).toBe("Dry all the way home");
  answers["/api/rides"] = () => Promise.reject(new TypeError("offline"));
  await check("Check again"); // The icon, which is always there
  expect(tripTitle()).toMatch(/^No connection/);
  expect(screen.queryByText(/Dry all the way/)).toBeNull();
});

test("FR20, QR18: an answer that gets old while the page is open isn't dry any more", async () => {
  answerOnTheWay(GOOD);
  await openTrip();
  await check();
  expect(tripTitle()).toBe("Dry all the way home");
  vi.setSystemTime(new Date(`${THIS_DAY}T13:00`));
  await fireEvent(document, new Event("visibilitychange"));
  expect(tripTitle()).toBe("Check again before you go on");
  expect(screen.queryByText(/Dry all the way|Stay on your ride/)).toBeNull();
  // An old forecast that is all the server has
  answerOnTheWay({ ...GOOD, forecast: { ...FRESH, is_old: true } });
  await check("Try again");
  expect(tripTitle()).toBe("The forecast is old, so it may rain");
  expect(screen.getByText("Old forecast.")).toBeTruthy();
  expect(screen.getAllByRole("button", { name: "Check again" })).toHaveLength(2);
});

test("FR20, QR18: an answer is only for leaving soon, and the focus isn't lost", async () => {
  answerOnTheWay(GOOD);
  await openTrip();
  await check();
  const wait = async (time: string) => {
    vi.setSystemTime(new Date(`${THIS_DAY}T${time}`));
    await fireEvent(document, new Event("visibilitychange"));
  };
  await wait("10:14");
  expect(tripTitle()).toBe("Dry all the way home");
  await wait("10:16");
  expect(tripTitle()).toBe("Check again before you go on");
  expect(screen.getByText(/^The answer from 10:00 was for leaving then\./)).toBeTruthy();
  await vi.waitFor(() => expect(document.activeElement?.id).toBe("trip-title"));
  await check("Try again");
  expect(tripTitle()).toBe("Dry all the way home");
});

const AROUND: Loop = {
  ...GOOD,
  passes: [],
  closed_on_plan: { name: "Klausen", metres: 40_000 },
};

test("FR20, QR18, FR21: a closed pass on the planned way comes first, and the way around has to be opened", async () => {
  answerOnTheWay(AROUND);
  await openTrip();
  await check();
  const { planned } = sent("/api/rides")[0];
  expect(planned.length).toBeGreaterThan(1);
  expect(PLANNED.line).toEqual(expect.arrayContaining(planned));
  expect(tripTitle()).toBe("The Klausen is closed");
  expect(screen.getByText(/^This way goes around it\. Load it into your navigation/)).toBeTruthy();
  expect(screen.queryByText(/Dry all the way home|Stay on your ride/)).toBeNull();
  await press("Take the way around");
  expect(await screen.findByRole("button", { name: "Save GPX file" })).toBeTruthy();
});

test("FR20, FR61: a ban on the planned way says when, since when, and who says so", async () => {
  answerOnTheWay({ ...AROUND, closed_on_plan: { ...AROUND.closed_on_plan!, ban: BAN } });
  await openTrip();
  await check();
  expect(tripTitle()).toBe(`The Klausen is closed to motorcycles ${BAN.when}`);
  const source = screen.getByRole("link", { name: "source for the ban" });
  expect(source.getAttribute("href")).toBe(BAN.source);
  expect(text(source.parentElement!)).toContain("As of 29 December 2026");
});

test("FR20, QR18: a closed road says how far it is, unless the way itself is closed", async () => {
  const place = { name: null, metres: 12_000 };
  answerOnTheWay({ ...AROUND, closed_on_plan: place });
  await openTrip();
  await check();
  expect(tripTitle()).toBe("A road is closed in 12 km");
  answerOnTheWay({
    ...GOOD,
    passes: [{ ...PASS, status: "closed" }],
    closed_on_plan: { name: "Klausen", metres: 1 },
  });
  await check("Check again");
  expect(tripTitle()).toBe("The Klausen is closed");
  expect(screen.queryByText(/around it/)).toBeNull();
  expect(screen.getByRole("button", { name: "Go on as planned" })).toBeTruthy();
});

test("FR20, QR18: with an old forecast, the way around can still be opened", async () => {
  answerOnTheWay({ ...AROUND, forecast: { ...FRESH, is_old: true } });
  await openTrip();
  await check();
  expect(tripTitle()).toBe("The Klausen is closed");
  expect(screen.getByText(/^This way goes around it\./)).toBeTruthy();
  expect(screen.getByText("Old forecast.")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Take the way around" })).toBeTruthy();
});

test.each(["without a network", "after 15 minutes"])(
  "FR20, QR9, QR18: %s, a known closure stays, and so does the way around",
  async (when) => {
    answerOnTheWay(AROUND);
    await openTrip();
    await check();
    if (when === "without a network") {
      answers["/api/rides"] = () => Promise.reject(new TypeError("offline"));
      await check("Check again");
      expect(tripTitle()).toMatch(/^No connection/);
    } else {
      vi.setSystemTime(new Date(`${THIS_DAY}T10:20`));
      await fireEvent(document, new Event("visibilitychange"));
      expect(tripTitle()).toBe("Check again before you go on");
    }
    expect(screen.getByText(/The Klausen is closed, as of the check at 10:00\./)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
    await press("Take the way around");
    expect(await screen.findByRole("button", { name: "Save GPX file" })).toBeTruthy();
  },
);

test("FR20, QR9: without a new answer, the way around that leaves now can be opened", async () => {
  const later = { ...AROUND, forecast: { ...FRESH, departure: today("12:30") } };
  answerOnTheWay({ ...STORMY, passes: [], closed_on_plan: AROUND.closed_on_plan }, later);
  await openTrip();
  await check();
  const chosen = screen.getByRole<HTMLInputElement>("radio", { name: /leaving at 12:30/ });
  expect(chosen.checked).toBe(true);
  answers["/api/rides"] = () => Promise.reject(new TypeError("offline"));
  await check("Check again");
  await press("Take the way around");
  const saved = watchSaving();
  await press("Save GPX file");
  await screen.findByRole("heading", { name: /^Before you save this ride/ }); // The storm
  expect(saved).toHaveLength(0);
});

test("FR20, QR6, QR19: a warning that is open isn't closed by the time, and nothing scrolls", async () => {
  answerOnTheWay(STORMY, STORMY);
  await openTrip();
  await check();
  await press("Go on as planned");
  await press("Save GPX file");
  await screen.findByRole("heading", { name: /^Before you save this ride/ });
  vi.setSystemTime(new Date(`${THIS_DAY}T10:20`));
  const scrolled = vi.spyOn(Element.prototype, "scrollIntoView");
  await fireEvent(document, new Event("visibilitychange"));
  expect(screen.getByRole("heading", { name: /^Before you save this ride/ })).toBeTruthy();
  await press("Cancel");
  await fireEvent(document, new Event("visibilitychange"));
  expect(tripTitle()).toBe("Check again before you go on");
  await vi.waitFor(() => expect(document.activeElement?.id).toBe("trip-title"));
  expect(scrolled).not.toHaveBeenCalled();
});

test.each([
  ["missing", { closures_checked: null }, "Dry all the way home, but closed roads aren't known"],
  [
    "old",
    { closures_checked: today("06:00") },
    "Dry all the way home, but the list of closed roads is old",
  ],
])("FR20, QR18: with the list of closed roads %s, it isn't only dry", async (_, more, title) => {
  answerOnTheWay(GOOD);
  answers["/api/rides"] = () => Response.json({ ...FOUND, ...more, loops: [GOOD] });
  await openTrip();
  await check();
  expect(tripTitle()).toBe(title);
  expect(screen.queryByText(/Stay on your ride/)).toBeNull();
});

test("FR20, FR21: waiting isn't offered if a road on the way closes until then", async () => {
  const forecast = { ...FRESH, departure: today("12:30"), back: today("16:30") };
  const later = { ...GOOD, forecast, closed_on_plan: AROUND.closed_on_plan };
  answerOnTheWay(STORMY, later);
  await openTrip();
  await check();
  expect(screen.getByText(/^Dryline found nothing better/)).toBeTruthy();
  expect(ways()).toEqual([]);
});

test("FR20: a late rider can say that the stops of the way out are still ahead", async () => {
  answerOnTheWay(GOOD);
  const [a, b, c] = [PLANNED.line[0]!, [9.2, 47], [9.2, 46.8]] as [number, number][];
  const there = { name: "Top", lon: 9.2, lat: 46.8 };
  const twice = { ...PLANNED, line: [a, b, c, b, a] as [number, number][], waypoints: [there] };
  answers["/api/suggestions"] = () => Response.json({ ...FOUND, loops: [twice] });
  await openTrip((done: PositionCallback) =>
    done({ coords: { longitude: 8.8, latitude: 47.0 } } as GeolocationPosition),
  );
  vi.setSystemTime(new Date(`${THIS_DAY}T14:00`));
  await check();
  expect(
    screen.getByText(/^By your plan, 1 stop is already behind you, so it is left out\.$/),
  ).toBeTruthy();
  expect(sent("/api/rides")[0].stops).toHaveLength(2);
  await check("It is still ahead");
  expect(sent("/api/rides").at(-1).stops[1]).toEqual({ lon: 9.2, lat: 46.8 });
  expect(screen.queryByText(/left out/)).toBeNull();
});

test("FR20, FR38: without a location, the rider can tap the map", async () => {
  answerOnTheWay(GOOD);
  await openTrip((_: unknown, failed: () => void) => failed());
  await check();
  expect(tripTitle()).toBe("Your location isn't available");
  expect(onMap.onpick([8.75, 47.034])).toBe(true);
  await vi.waitFor(() => expect(tripTitle()).toBe("Dry all the way home"));
  expect(sent("/api/rides")[0].stops[0]).toEqual({ lon: 8.75, lat: 47.034 });
  expect(onMap.onpick([8.7, 47])).toBe(false); // Another tap does nothing.
  await check("Check again");
  await press("Whole ride");
  await screen.findByRole("heading", { name: "Klausen" });
  expect(onMap.onpick([8.7, 47])).toBe(false);
});

test("FR20, FR38: on a phone, the button opens the map for that", async () => {
  isDesktop = false;
  answerOnTheWay(GOOD);
  await openTrip((_: unknown, failed: () => void) => failed());
  await check();
  await press("Show the map");
  await vi.waitFor(() => expect(document.querySelector(".view.open")).toBeTruthy());
  expect(document.querySelector(".top")!.textContent).toContain("Tap the map where you are");
});

test("FR20: whoever leaves the screen gets no late place, and finds the loops of the meantime", async () => {
  answerOnTheWay(GOOD);
  const more = inParts();
  let arrive = () => {};
  const locate = vi.fn((done: PositionCallback) => void (arrive = () => HERE(done)));
  await openTrip(locate);
  await press(CHECK);
  expect(screen.getAllByText("Checking…").length).toBeGreaterThan(1);
  await press(/^Checking/); // A second tap does nothing.
  expect(locate).toHaveBeenCalledOnce();
  more.send({ loops: [MADE] });
  more.end();
  await new Promise((done) => setTimeout(done, 50)); // Nothing on this screen tells that they came.
  await press("Whole ride");
  arrive();
  await screen.findByRole("heading", { name: "Klausen" });
  await press("All 2 rides");
  await screen.findByRole("heading", { name: "2 rides fit your day" });
  expect(sent("/api/rides")).toHaveLength(0);
  expect(sent("/api/generated")).toHaveLength(1); // It went on.
});

test("FR20: whoever leaves while other ways are searched keeps the whole ride", async () => {
  answerOnTheWay(STORMY);
  let answer = () => {};
  const all = answers["/api/generated"]!;
  answers["/api/generated"] = (body, url) =>
    JSON.parse(body).end
      ? new Promise<Response>((done) => {
          answer = () => done(Response.json({ ...FOUND, loops: [DRY_WAY] }));
        })
      : all(body, url);
  await openTrip();
  await press(CHECK);
  await vi.waitFor(() => expect(sent("/api/generated")).toHaveLength(2));
  await press("Whole ride");
  await screen.findByRole("heading", { name: "Klausen" });
  answer();
  await new Promise((done) => setTimeout(done, 50));
  expect(screen.getByRole("heading", { name: "Klausen" })).toBeTruthy();
  await press("Back to the list");
  expect(titles().map((one) => one.trim())).toEqual(["Klausen"]);
});

/** The app opens again at this time of the day on which the ride was saved. */
async function openSavedAt(time: string) {
  answerOnTheWay(GOOD);
  vi.useFakeTimers({ toFake: ["Date"], now: new Date(`${THIS_DAY}T08:00`) });
  await saveAndReturn();
  vi.setSystemTime(new Date(`${THIS_DAY}T${time}`));
  vi.stubGlobal("navigator", { onLine: true, geolocation: { getCurrentPosition: HERE } });
  render(App);
  await fireEvent.click(screen.getByRole("button", { name: /^Klausen 200 km/ }));
}

test.each([
  ["08:29", false],
  ["08:30", true],
  ["14:59", true],
  ["15:00", false],
])("FR20: at %s, a saved ride from 08:30 to 15:00 opens at the stop: %s", async (time, isTrip) => {
  await openSavedAt(time);
  await screen.findByRole("heading", { name: isTrip ? /^Check the weather/ : "Klausen" });
  expect(sent("/api/rides")).toHaveLength(isTrip ? 0 : 1);
  if (!isTrip) return;
  await press("Whole ride"); // As it opens at other times
  await screen.findByRole("heading", { name: "Klausen" });
  await vi.waitFor(() => expect(sent("/api/rides")).toHaveLength(1));
});

test("FR20: a saved ride that is underway is offered at the start, also after its whole ride was opened", async () => {
  await openSavedAt("08:00");
  await screen.findByRole("heading", { name: "Klausen" });
  cleanup();
  render(App);
  const CARD = "Check the rest of the ride";
  expect(screen.queryByRole("button", { name: CARD })).toBeNull();
  vi.setSystemTime(new Date(`${THIS_DAY}T10:00`));
  await fireEvent(document, new Event("visibilitychange"));
  expect(screen.getByText(/planned until 15:00/)).toBeTruthy();
  await press(CARD);
  await screen.findByRole("heading", { name: /^Check the weather/ });
  // The new calculation leaves later, but the plan stays.
  const later = { ...PLANNED.forecast, departure: today("11:00") };
  const before = sent("/api/rides").length;
  answers["/api/rides"] = () =>
    Response.json({ ...FOUND, loops: [{ ...PLANNED, forecast: later }] });
  await press("Whole ride");
  await vi.waitFor(() => expect(sent("/api/rides")).toHaveLength(before + 1));
  const main = await screen.findByRole("button", { name: CHECK });
  expect(main.className).toContain("primary");
  expect(screen.getByRole("button", { name: "Share" }).className).not.toContain("primary");
  await vi.waitFor(() => expect(screen.queryByText(/This is how the ride was/)).toBeNull());
  await press("Change times");
  expect(screen.getByRole("button", { name: CARD })).toBeTruthy();
});

test("FR20: during a ride, another try after a missing network still keeps the plan", async () => {
  await openSavedAt("10:00");
  await screen.findByRole("heading", { name: /^Check the weather/ });
  const answer = answers["/api/rides"]!;
  answers["/api/days"] = answers["/api/rides"] = () => Promise.reject(new TypeError("offline"));
  await press("Whole ride");
  await vi.waitFor(() => expect(sent("/api/rides")).toHaveLength(1));
  const group = await screen.findByRole("group", { name: "This ride on each day" });
  await vi.waitFor(() => expect(within(group).getAllByText("Unknown")).toHaveLength(5));
  const before = localStorage.getItem("dryline-rides");
  answers["/api/rides"] = answer;
  await fireEvent.click(within(group).getByRole("button", { pressed: true }));
  await vi.waitFor(() => expect(screen.queryByText(/This is how the ride was/)).toBeNull());
  expect(sent("/api/rides")).toHaveLength(2);
  expect(localStorage.getItem("dryline-rides")).toBe(before);
});

test("FR30: a ride that ends later than planned still has today among its days", async () => {
  await openSavedAt("08:00");
  await screen.findByRole("heading", { name: "Klausen" });
  cleanup();
  const rides = JSON.parse(localStorage.getItem("dryline-rides")!);
  for (const { plan } of rides) plan.ride.back = "14:00"; // The ride takes until 15:00.
  localStorage.setItem("dryline-rides", JSON.stringify(rides));
  vi.setSystemTime(new Date(`${THIS_DAY}T14:30`));
  render(App);
  await fireEvent.click(screen.getByRole("button", { name: /^Klausen 200 km/ }));
  await press("Whole ride");
  const group = await screen.findByRole("group", { name: "This ride on each day" });
  expect(within(group).getAllByRole("button")).toHaveLength(5);
  expect(sent("/api/days").at(-1).days[0]).toBe(THIS_DAY);
});

test("FR20: a ride that was only opened also says until when it is planned, but has no card", async () => {
  await openSavedAt("08:00");
  await screen.findByRole("heading", { name: "Klausen" });
  cleanup();
  const rides = JSON.parse(localStorage.getItem("dryline-rides")!);
  localStorage.setItem(
    "dryline-rides",
    JSON.stringify(rides.map((one: object) => ({ ...one, isFavourite: false }))),
  );
  vi.setSystemTime(new Date(`${THIS_DAY}T10:00`));
  render(App);
  expect(text(screen.getByRole("button", { name: /^Klausen 200 km, opened lately/ }))).toContain(
    "Planned until 15:00",
  );
  expect(screen.queryByText("On your ride?")).toBeNull();
});

/** Opens the saved ride at this time, after its plan was changed on the device. */
async function reopenAt(time: string, change: (saved: Saved) => void = () => {}) {
  await openSavedAt("08:00");
  await screen.findByRole("heading", { name: "Klausen" });
  await isCalculated();
  cleanup();
  const rides = JSON.parse(localStorage.getItem("dryline-rides")!) as Saved[];
  rides.forEach(change);
  localStorage.setItem("dryline-rides", JSON.stringify(rides));
  asked = [];
  answers["/api/days"] = (body) =>
    Response.json(JSON.parse(body).days.map((date: string) => ({ ...outlookOn(0), date })));
  vi.setSystemTime(new Date(`${THIS_DAY}T${time}`));
  render(App);
  await fireEvent.click(screen.getByRole("button", { name: /^Klausen \d+ km/ }));
}
const dayBar = () => screen.findByRole("group", { name: "This ride on each day" });
const dayCells = async () => within(await dayBar()).getAllByRole<HTMLButtonElement>("button");
const chosenDay = async () => (await dayCells()).find((day) => day.ariaPressed === "true")?.id;
const isCalculated = () =>
  vi.waitFor(() => expect(screen.queryByText(/This is how the ride was/)).toBeNull());
const daysReady = () =>
  vi.waitFor(async () => expect((await dayCells()).some((day) => day.disabled)).toBe(false));

test("FR30: a tap on Change times while a day is loading keeps the ride", async () => {
  await reopenAt("08:00");
  await isCalculated();
  await daysReady();
  answers["/api/rides"] = () => new Promise(() => {});
  await fireEvent.click((await dayCells())[2]!);
  await press("Change times");
  expect(screen.getByRole("button", { name: "Update your ride" })).toBeTruthy();
});

test("FR30: after several quick taps, the bar marks the day of the ride", async () => {
  await reopenAt("08:00");
  await isCalculated();
  await daysReady();
  const done: (() => void)[] = [];
  answers["/api/rides"] = () => new Promise((give) => done.push(() => give(Response.json(FOUND))));
  const [, second, third] = await dayCells();
  for (const day of [third!, second!, third!, third!]) await fireEvent.click(day);
  for (const give of done) {
    give();
    await new Promise((later) => setTimeout(later, 10));
  }
  expect(sent("/api/rides").at(-1).date).toBe(inDays(2));
  expect(await chosenDay()).toBe(`day-${inDays(2)}`);
  expect(loadRides()[0]!.plan!.ride.date).toBe(inDays(2));
  // Also after everything on the device was deleted
  await fireEvent.click(screen.getByRole("button", { name: "Delete everything", hidden: true }));
  await fireEvent.click(screen.getByRole("button", { name: "Yes, delete it all", hidden: true }));
  await vi.waitFor(() => expect(loadRides()).toEqual([]));
  expect(await chosenDay()).toBe(`day-${inDays(2)}`);
});

test("FR30: a tap on the day that the app chose keeps the ride for it", async () => {
  await reopenAt("16:00", ({ plan, found }) => {
    plan!.ride.date = inDays(-1);
    found.loops[0]!.forecast.back = `${inDays(-1)}T12:00:00Z`;
  });
  await isCalculated();
  const next = sent("/api/rides")[0].date;
  expect(loadRides()[0]!.plan!.ride.date).toBe(inDays(-1));
  await daysReady();
  await fireEvent.click((await dayCells()).find((day) => day.id === `day-${next}`)!);
  await vi.waitFor(() => expect(loadRides()[0]!.plan!.ride.date).toBe(next));
  expect(loadRides()[0]!.isFavourite).toBe(true);
});

test("FR30, QR6: from beyond the forecast, a ride moves to the first day on which it fits", async () => {
  await reopenAt("08:00", ({ plan, found }) => {
    plan!.ride.date = inDays(20);
    const { forecast } = found.loops[0]!;
    [forecast.departure, forecast.back] = [`${inDays(20)}T09:00:00Z`, `${inDays(20)}T15:00:00Z`];
  });
  cleanup();
  answers["/api/days"] = () => Response.json([1, 2, 3, 4].map((day) => outlookOn(day)));
  render(App);
  await fireEvent.click(screen.getByRole("button", { name: /^Klausen \d+ km/ }));
  await isCalculated();
  await press("Show the next 5 days");
  await vi.waitFor(() => expect(document.activeElement?.id).toBe(`day-${inDays(1)}`));
  expect(sent("/api/rides").at(-1).date).toBe(inDays(1));
});

test("QR6: the focus isn't lost if the ride began or ended while the app was away", async () => {
  await reopenAt("08:00");
  await isCalculated();
  const comeBackAt = async (time: string) => {
    vi.setSystemTime(new Date(`${THIS_DAY}T${time}`));
    await fireEvent(document, new Event("visibilitychange"));
    await new Promise((done) => setTimeout(done, 10));
  };
  screen.getByRole("button", { name: "Share" }).focus();
  await comeBackAt("10:00");
  expect(document.activeElement).not.toBe(document.body);
  screen.getByRole("button", { name: CHECK }).focus();
  await comeBackAt("16:00");
  expect(document.activeElement).not.toBe(document.body);
  await comeBackAt("10:00");
  await press("Change times");
  screen.getByRole("button", { name: "Check the rest of the ride" }).focus();
  await comeBackAt("16:00");
  expect(document.activeElement?.id).toBe("saved-title");
});

test("FR20: a ride that is moved to another day isn't underway any more", async () => {
  await reopenAt("10:00");
  await press("Whole ride");
  await isCalculated();
  expect((await screen.findByRole("button", { name: CHECK })).className).toContain("primary");
  await daysReady();
  const later = { ...PLANNED.forecast, departure: `${inDays(2)}T08:00:00Z` };
  const loops = [{ ...PLANNED, forecast: { ...later, back: `${inDays(2)}T12:00:00Z` } }];
  answers["/api/rides"] = () => Response.json({ ...FOUND, loops });
  await press("Change times");
  await fireEvent.input(screen.getByLabelText("Date"), { target: { value: inDays(2) } });
  await press("Update your ride");
  await vi.waitFor(() => expect(sent("/api/rides").at(-1).date).toBe(inDays(2)));
  await vi.waitFor(() =>
    expect(screen.getByRole("button", { name: "Share" }).className).toContain("primary"),
  );
  expect(screen.queryByRole("button", { name: CHECK })).toBeNull();
});

test("FR20: after midnight, a ride that is underway stays as it was, and later it is over", async () => {
  const pastMidnight = ({ plan, found }: Saved) => {
    plan!.ride.date = inDays(-1);
    const { forecast } = found.loops[0]!;
    [forecast.departure, forecast.back] = [
      new Date(`${inDays(-1)}T20:00`).toISOString(),
      today("01:00"),
    ];
  };
  await reopenAt("00:15", pastMidnight);
  const before = localStorage.getItem("dryline-rides");
  await press("Whole ride");
  await new Promise((done) => setTimeout(done, 20));
  expect(sent("/api/rides")).toHaveLength(0);
  expect(screen.getByText(/This is how the ride was/)).toBeTruthy();
  await press(CHECK);
  await press("Whole ride");
  cleanup();
  render(App);
  await fireEvent.click(screen.getByRole("button", { name: /^Klausen \d+ km/ }));
  vi.setSystemTime(new Date(`${THIS_DAY}T07:00`)); // The screen stayed open.
  await press("Whole ride");
  await isCalculated();
  expect(await chosenDay()).toBe(`day-${THIS_DAY}`);
  expect(localStorage.getItem("dryline-rides")).toBe(before);
});

test("FR20: a ride that began while its screen was open keeps its plan", async () => {
  await reopenAt("08:20");
  await isCalculated();
  await press("Change times");
  const answer = answers["/api/rides"]!;
  answers["/api/rides"] = () => Promise.reject(new TypeError("offline"));
  await fireEvent.click(screen.getByRole("button", { name: /^Klausen \d+ km/ }));
  await screen.findByRole("alert");
  await daysReady();
  const before = localStorage.getItem("dryline-rides");
  answers["/api/rides"] = answer;
  vi.setSystemTime(new Date(`${THIS_DAY}T10:00`)); // Nobody left the screen.
  await fireEvent.click((await dayCells())[0]!);
  await isCalculated();
  expect(localStorage.getItem("dryline-rides")).toBe(before);
});

test("FR30: a ride that is underway can't begin again today, and its day says so", async () => {
  await reopenAt("10:00");
  answers["/api/days"] = () => Response.json([1, 2, 3, 4].map((day) => outlookOn(day)));
  await press("Whole ride");
  await isCalculated();
  await vi.waitFor(async () => expect(text((await dayCells())[0]!)).toContain("Underway"));
});

test("FR20, FR29: a ride that was deleted on this screen doesn't come back", async () => {
  await openSavedAt("10:00");
  await screen.findByRole("heading", { name: /^Check the weather/ });
  await fireEvent.click(screen.getByRole("button", { name: "Delete everything", hidden: true }));
  await fireEvent.click(screen.getByRole("button", { name: "Yes, delete it all", hidden: true }));
  await press("Whole ride");
  await screen.findByRole("heading", { name: "Klausen" });
  await new Promise((done) => setTimeout(done, 50));
  expect(localStorage.getItem("dryline-rides") ?? "[]").toBe("[]");
});

test("FR20, FR57: after a surprise, the map has all ways, and a tap on one shows its warnings", async () => {
  answerOnTheWay(STORMY, STORMY, [DRY_WAY]);
  await openTrip();
  await press("Whole ride");
  await press("Back to the list");
  await press("Change");
  await press("Surprise me");
  await press(ON_THE_WAY);
  await check();
  expect(onMap.loops).toHaveLength(2);
  await press("Hide panel");
  onMap.onselect!(onMap.loops[1]!);
  await vi.waitFor(() => expect(screen.getByRole("button", { name: "Hide panel" })).toBeTruthy());
  expect(screen.getByRole<HTMLInputElement>("radio", { name: /As planned/ }).checked).toBe(true);
});

test("FR20, QR18: before the check, what comes next is by the plan, and an expired status is unknown", async () => {
  const expired = { ...PASS, date: inDays(-40), expires: inDays(-1) };
  const planned = { ...PLANNED, passes: [expired] };
  answerOnTheWay(GOOD);
  answers["/api/suggestions"] = () => Response.json({ ...FOUND, loops: [planned] });
  await openTrip();
  expect(screen.getByText("Status unknown")).toBeTruthy();
  expect(screen.queryByText(/^Open, as of/)).toBeNull();
  expect(screen.getByText(/by your plan, not measured/)).toBeTruthy();
});

test("FR20, FR26: a saved ride from a link opens at the stop without a network, and keeps its own roads", async () => {
  answerOnTheWay(GOOD);
  answers["/api/days"] = () => Response.json([]);
  answers["/api/rides"] = () =>
    Response.json({ ...FOUND, loops: [{ ...PLANNED, line: SHARED_LINE }] });
  vi.useFakeTimers({ toFake: ["Date"], now: new Date(`${THIS_DAY}T08:00`) });
  const roads = { ...DEFAULT_ROADS, tolls: !DEFAULT_ROADS.tolls };
  const link = { ...LINK, date: THIS_DAY, time: "08:30", breakMinutes: 30, roads };
  location.hash = new URL(toLink(link, "https://x.ch/")).hash;
  render(App);
  await press("Save on this device");
  await screen.findByRole("button", { name: "Saved" });
  cleanup();
  location.hash = "";
  await new Promise((done) => setTimeout(done)); // The browser tells the page later.
  asked = [];
  vi.setSystemTime(new Date(`${THIS_DAY}T10:00`));
  vi.stubGlobal("navigator", { onLine: true, geolocation: { getCurrentPosition: HERE } });
  render(App);
  await fireEvent.click(screen.getByRole("button", { name: /^Sunday ride 200 km/ }));
  await vi.waitFor(() => expect(tripTitle()).toMatch(/^Check the weather/));
  expect(sent("/api/rides")).toHaveLength(0);
  await check();
  expect(sent("/api/rides")[0]).toMatchObject({
    roads: { tolls: roads.tolls },
    break_minutes: null,
  });
  await press("Whole ride");
  await screen.findByRole("heading", { name: "Sunday ride" });
  await vi.waitFor(() => expect(sent("/api/rides")).toHaveLength(2));
});

test("QR18: a saved pass status runs out", async () => {
  const open = { ...OPEN, date: inDays(-40), expires: inDays(-1) };
  answers["/api/suggestions"] = () =>
    Response.json({ ...FOUND, loops: [{ ...LOOP, passes: [open] }] });
  await saveAndReturn();
  answers["/api/rides"] = answers["/api/days"] = () => Promise.reject(new TypeError("offline"));
  render(App);
  await fireEvent.click(screen.getByRole("button", { name: /^Klausen 200 km/ }));
  expect(await screen.findByText("Pass status unknown.")).toBeTruthy();
  expect(screen.queryByText(/open, as of/)).toBeNull();
});

test("FR46: the heights along a saved ride are kept with it", async () => {
  await saveAndReturn();
  await vi.waitFor(() => {
    const [ride] = JSON.parse(localStorage.getItem("dryline-rides")!);
    expect(ride.found.loops[0].heights).toEqual([
      { distance: 0, height: 408 },
      { distance: 200_000, height: 1948 },
    ]);
  });
  answers["/api/rides"] = answers["/api/days"] = () => Promise.reject(new TypeError("offline"));
  answers["profile.json"] = answers["/api/rides"];
  render(App);
  await fireEvent.click(screen.getByRole("button", { name: /^Klausen 200 km/ }));
  await vi.waitFor(() => expect(document.body.textContent).toMatch(/1[’' ,]?948 m/));
});

test("FR29, FR46: a ride that was only opened keeps its map too", async () => {
  await saveAndReturn();
  const tiles = new Map<string, unknown>();
  const added: string[] = [];
  vi.stubGlobal("caches", {
    open: async () => ({
      add: async (url: string) => added.push(url),
      match: async (url: string) => tiles.get(url),
      put: async (url: string, answer: unknown) => tiles.set(url, answer),
      keys: async () => [...tiles.keys()].map((url) => ({ url })),
      delete: async (url: string) => tiles.delete(url),
    }),
  });
  vi.stubGlobal("navigator", { serviceWorker: { controller: {} } });
  answerOwnRides();
  answers[".pbf"] = () => new Response("tile");
  const letters = "https://vectortiles3.geo.admin.ch/fonts/Frutiger/0-255.pbf";
  vi.spyOn(performance, "getEntriesByType").mockReturnValue([
    { name: letters } as PerformanceEntry,
  ]);
  render(App);
  await fireEvent.click(screen.getByRole("button", { name: /^Klausen 200 km/ }));
  await vi.waitFor(() => expect(tiles.size).toBeGreaterThan(20));
  expect(added).toEqual([letters.replace("vectortiles3", "vectortiles")]);
  vi.restoreAllMocks();
});

test("QR7, QR18: a card says that its forecast is old, however many warnings come first", async () => {
  const forecast = {
    ...FORECAST,
    outlook: "over" as const,
    over: ["rain" as const],
    is_old: true,
    sunset: "2027-07-03T19:00:00Z",
    parts: [{ ...PART, rain: 1, thunderstorm: true, ice: true, strong_gusts: true }],
  };
  answers["/api/suggestions"] = () => Response.json({ ...FOUND, loops: [{ ...LOOP, forecast }] });
  await findLoops();
  const card = await screen.findByRole("button", { name: /Details/ });
  expect(text(card)).toMatch(/Thunderstorm possible.*Ice possible.*Old forecast.*\+\d more/);
  expect(screen.getByText(/^\s*Forecast Saturday 3 July, 08:00/)).toBeTruthy();
});

test("FR29: a ride that is still loading isn't kept after everything was deleted", async () => {
  await saveAndReturn();
  let arrive = () => {};
  answers["/api/rides"] = () =>
    new Promise((done) => (arrive = () => done(Response.json({ ...FOUND, loops: [LOOP] }))));
  render(App);
  await fireEvent.click(screen.getByRole("button", { name: /^Klausen 200 km/ }));
  await vi.waitFor(() => expect(sent("/api/rides")).toHaveLength(1));
  await fireEvent.click(screen.getByRole("button", { name: "Delete everything", hidden: true }));
  await fireEvent.click(screen.getByRole("button", { name: "Yes, delete it all", hidden: true }));
  arrive();
  await vi.waitFor(() => expect(document.querySelector('[aria-busy="false"]')).toBeTruthy());
  await new Promise((done) => setTimeout(done));
  expect(localStorage.getItem("dryline-rides")).toBeNull();
});

test("FR29: settings can be deleted without any saved ride", async () => {
  render(App);
  expect(screen.queryByRole("button", { name: "Delete everything", hidden: true })).toBeNull();
  await chooseZurich();
  const leave = () => screen.getByLabelText<HTMLInputElement>("Leave at").value;
  const usual = leave();
  await fireEvent.change(screen.getByLabelText("Leave at"), { target: { value: "05:15" } });
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  await fireEvent.click(await screen.findByRole("button", { name: "Change" }));
  await fireEvent.click(screen.getByRole("button", { name: "Delete everything", hidden: true }));
  await fireEvent.click(screen.getByRole("button", { name: "Yes, delete it all", hidden: true }));
  expect(localStorage).toHaveLength(0);
  expect(screen.queryByRole("button", { name: "Delete everything", hidden: true })).toBeNull();
  expect(leave()).toBe(usual); // Not the times of before
});

test("FR43: warns if the ride begins before sunrise", async () => {
  withForecast({ sunrise: "2027-07-03T10:15:00Z" });
  await findLoops();
  await openLoop();
  const dark = text((await screen.findByText("Before sunrise.")).closest("p")!);
  expect(dark).toContain("The sun rises at 12:15");
});

test("FR1: breaks that aren't automatic are named in their closed row", async () => {
  render(App);
  const row = () => text(screen.getByText("Breaks, roads, and weather limits").parentElement!);
  expect(row()).toContain("breaks every 1.5 h, no rain");
  await fireEvent.change(screen.getByLabelText("Breaks"), { target: { value: "45" } });
  expect(row()).toContain("45 min of breaks");
  expect(row()).not.toContain("every 1.5 h");
});

const SPECIAL = ["Fewer options", "Open a GPX file", "Weather in numbers", "Expand"];

const TITLE = "Find a motorcycle ride that fits your day";
const EXAMPLE = "See an example from Zürich";
const isWelcomed = () =>
  !!screen.queryByRole("button", { name: EXAMPLE }) &&
  !screen.queryByRole("button", { name: "Find rides" });

/** The app after a reload. */
function reload() {
  cleanup();
  render(App);
}

test("FR55: the first visit says what the app is for, until the rider plans a ride", async () => {
  localStorage.clear();
  render(App);
  expect(isWelcomed()).toBe(true);
  expect(screen.getAllByRole("heading", { level: 1 }).map(text)).toEqual([TITLE]);
  expect(asked).toHaveLength(0);
  reload(); // Only looking at it doesn't close it.
  expect(isWelcomed()).toBe(true);
  await fireEvent.click(screen.getByRole("button", { name: "Plan a ride" }));
  expect(isWelcomed()).toBe(false);
  await vi.waitFor(() => expect(document.activeElement?.id).toBe("start"));
  expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
  reload();
  expect(isWelcomed()).toBe(false);
  expect(screen.queryByRole("radio", { name: "A to B" })).toBeNull(); // Still the simple view (FR52)
});

test("FR55: the example is a normal search for tomorrow, and changes no settings", async () => {
  vi.useFakeTimers({ toFake: ["Date"], now: Date.parse("2026-12-28T10:10+01:00") });
  localStorage.clear();
  render(App);
  await fireEvent.click(screen.getByRole("button", { name: EXAMPLE }));
  await screen.findByRole("heading", { name: "One ride fits your day" });
  const [example] = sent("/api/suggestions");
  expect(example).toMatchObject({ date: "2026-12-29", end: null, break_minutes: null });
  expect(example).toMatchObject({ leave: "08:30", back: "16:30" });
  expect(example.start).toEqual({ lon: 8.5402, lat: 47.3782 });
  expect(text(document.querySelector(".summary")!)).toContain("Zürich main station");
  expect(Object.keys(localStorage)).toEqual(["dryline-view"]);
  // It can be changed like an own search.
  await fireEvent.click(screen.getByRole("button", { name: "Change" }));
  expect(isWelcomed()).toBe(false);
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  await vi.waitFor(() => expect(sent("/api/suggestions")).toHaveLength(2));
  expect(sent("/api/suggestions")[1]).toEqual(example);
  reload();
  expect(isWelcomed()).toBe(false);
  expect(screen.queryByRole("radio", { name: "A to B" })).toBeNull(); // Still the simple view (FR52)
});

test("FR55, QR9: if the example fails, it says why, and the form can be used", async () => {
  localStorage.clear();
  answers["/api/suggestions"] = () => Promise.reject(new TypeError("offline"));
  render(App);
  await fireEvent.click(screen.getByRole("button", { name: EXAMPLE }));
  expect(await screen.findByRole("alert")).toBeTruthy();
  expect(isWelcomed()).toBe(false);
  expect(screen.getByRole("button", { name: "Find rides" })).toBeTruthy();
});

test.each([
  ["dryline-preferences", '{"riding":300}'],
  ["dryline-view", '"simple"'],
])("FR55: whoever has %s already doesn't see the welcome", (key, value) => {
  localStorage.clear();
  localStorage.setItem(key, value);
  render(App);
  expect(isWelcomed()).toBe(false);
});

test("FR55: whoever has rides already doesn't see the welcome", async () => {
  await saveAndReturn();
  localStorage.removeItem("dryline-view");
  localStorage.removeItem("dryline-preferences");
  reload();
  expect(isWelcomed()).toBe(false);
});

test("FR55: a shared ride opens directly, and planning an own one shows the welcome", async () => {
  localStorage.clear();
  answerOwnRides();
  location.hash = new URL(toLink(LINK, "https://x.ch/")).hash;
  render(App);
  expect(isWelcomed()).toBe(false);
  await screen.findByRole("heading", { name: "Sunday ride" });
  await fireEvent.click(screen.getByRole("button", { name: "Plan your own ride" }));
  expect(isWelcomed()).toBe(true);
  await vi.waitFor(() => expect(text(document.activeElement!)).toBe(TITLE));
});

test("FR55: an example that comes too late doesn't close the welcome", async () => {
  localStorage.clear();
  answerOwnRides();
  let arrive = () => {};
  answers["/api/suggestions"] = () =>
    new Promise((done) => (arrive = () => done(Response.json(FOUND))));
  render(App);
  await fireEvent.click(screen.getByRole("button", { name: EXAMPLE }));
  await vi.waitFor(() => expect(sent("/api/suggestions")).toHaveLength(1));
  location.hash = new URL(toLink(LINK, "https://x.ch/")).hash;
  await fireEvent(window, new HashChangeEvent("hashchange"));
  await screen.findByRole("heading", { name: "Sunday ride" });
  await fireEvent.click(screen.getByRole("button", { name: "Plan your own ride" }));
  arrive();
  await new Promise((done) => setTimeout(done, 20));
  expect(isWelcomed()).toBe(true);
  expect(text(document.activeElement!)).toBe(TITLE);
});

test("FR55: a tap on the map sets the start and closes the welcome", async () => {
  localStorage.clear();
  render(App);
  await vi.waitFor(() => expect(onMap?.onpick([8.5, 47.4])).toBe(true));
  await tick();
  expect(isWelcomed()).toBe(false);
  expect(screen.getByRole<HTMLInputElement>("combobox", { name: "Start" }).value).toBe(
    "Position on the map",
  );
});

test("FR28: a station close to the start isn't chosen by itself, also if it is the first", async () => {
  answerOwnRides();
  answers["/api/shared-stops"] = () =>
    Response.json({ proposed: [NEAR, FAR], stops: [], seconds_to_meeting: null });
  await findLoops();
  await openLoop();
  await fireEvent.click(await screen.findByRole("button", { name: "Share" }));
  await screen.findByRole("radio", { name: /Avia, 1.2 km/ });
  expect(screen.queryByRole("radio", { checked: true })).toBeNull();
});

test("FR55, QR6: deleting everything while the welcome is open keeps the focus on it", async () => {
  localStorage.clear();
  answerOwnRides();
  location.hash = new URL(toLink(LINK, "https://x.ch/")).hash;
  render(App);
  await screen.findByText(/^Dry[ ,]/); // Now the ride is kept.
  await fireEvent.click(screen.getByRole("button", { name: "Plan your own ride" }));
  const isOnTitle = () => expect(text(document.activeElement!)).toBe(TITLE);
  await vi.waitFor(isOnTitle);
  (document.activeElement as HTMLElement).blur(); // The rider goes to the settings.
  await fireEvent.click(screen.getByRole("button", { name: "Delete everything", hidden: true }));
  await fireEvent.click(screen.getByRole("button", { name: "Yes, delete it all", hidden: true }));
  await vi.waitFor(isOnTitle);
});

test("FR55, FR29: after everything was deleted, the next visit is like the first", async () => {
  await saveAndReturn();
  reload();
  await fireEvent.click(screen.getByRole("button", { name: "Delete everything", hidden: true }));
  await fireEvent.click(screen.getByRole("button", { name: "Yes, delete it all", hidden: true }));
  expect(isWelcomed()).toBe(false); // Nothing changes under the rider's hands.
  reload();
  expect(isWelcomed()).toBe(true);
});

test("FR55: where nothing can be saved, each visit shows the welcome, and it closes", async () => {
  localStorage.clear();
  const refuse = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new DOMException("no", "SecurityError");
  });
  render(App);
  await fireEvent.click(screen.getByRole("button", { name: "Plan a ride" }));
  expect(isWelcomed()).toBe(false);
  reload();
  expect(isWelcomed()).toBe(true);
  refuse.mockRestore();
});

test("FR52, QR5: new riders start with the simple view, and find loops without opening anything", async () => {
  localStorage.clear();
  render(App);
  await fireEvent.click(screen.getByRole("button", { name: "Plan a ride" }));
  await chooseZurich();
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  expect(screen.queryByRole("radio", { name: "A to B" })).toBeNull();
  expect(screen.queryByLabelText("Breaks")).toBeNull();
  await screen.findByRole("heading", { name: "One ride fits your day" });
  await openLoop();
  await vi.waitFor(() => expect(asked.some(({ url }) => url.includes("profile"))).toBe(true));
  for (const name of [...SPECIAL, "Edit waypoints", "Navigate", "Google Maps"]) {
    expect(screen.queryByText(name), name).toBeNull();
    expect(screen.queryByRole("button", { name }), name).toBeNull();
  }
  expect(screen.queryByRole("button", { name: "Rain" })).toBeNull();
  for (const name of ["Share", "Save GPX file", "Save on this device"])
    expect(screen.getByRole("button", { name })).toBeTruthy();
  // Their first search kept settings, but that doesn't make them experts.
  cleanup();
  render(App);
  expect(screen.getAllByRole("button", { name: "More options" }).length).toBeGreaterThan(0);
});

test("FR52: whoever has rides or settings already keeps the full view", () => {
  localStorage.clear();
  localStorage.setItem("dryline-preferences", '{"leave":"08:00"}');
  render(App);
  expect(screen.getByRole("radio", { name: "A to B" })).toBeTruthy();
});

test("FR52: the simple view names what isn't as usual, sends the same ride, and can reset it", async () => {
  render(App);
  await chooseZurich();
  const pick = (label: string, value: string) =>
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  await pick("Breaks", "30");
  await fireEvent.click(screen.getByLabelText("Motorways"));
  await fireEvent.input(screen.getByLabelText("With a full tank, km"), {
    target: { value: "250" },
  });
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  await fireEvent.click(await screen.findByRole("button", { name: "Change" }));
  await fireEvent.click(document.getElementById("options")!);
  expect(localStorage.getItem("dryline-view")).toBe('"simple"');
  const ALSO =
    "Also set: 30 min of breaks, motorways, range of 250 km, full at the start, 20% reserve";
  expect(document.body.textContent).toContain(ALSO);
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  await screen.findByRole("heading", { name: /ride fits/ });
  await vi.waitFor(() =>
    expect(asked.filter(({ url }) => url === "/api/suggestions")).toHaveLength(2),
  );
  const [first, second] = asked.filter(({ url }) => url === "/api/suggestions");
  expect(second!.body).toBe(first!.body);
  expect(text(document.querySelector(".summary")!)).toContain(ALSO); // Also beside the loops
  await fireEvent.click(screen.getByRole("button", { name: "Change" }));
  await fireEvent.click(screen.getByRole("button", { name: "Reset" }));
  expect(document.body.textContent).not.toContain("Also set");
  await vi.waitFor(() => expect(document.activeElement?.id).toBe("options"));
  expect(screen.getByRole<HTMLInputElement>("combobox", { name: "Start" }).value).toBe(
    "Zürich (ZH)",
  );
});

test("FR52: switching keeps a destination, and never asks for a field that isn't there", async () => {
  render(App);
  await chooseZurich();
  const options = () => fireEvent.click(document.getElementById("options")!);
  await fireEvent.click(screen.getByRole("radio", { name: "A to B" }));
  await options();
  expect(screen.getByRole("button", { name: "Find rides" })).toBeTruthy(); // Nothing chosen yet
  await options();
  const end = screen.getByRole("combobox", { name: "Destination" });
  await fireEvent.input(end, { target: { value: "Zürich" } });
  await fireEvent.click(await screen.findByRole("option", { name: "Zürich (ZH)" }));
  await options();
  expect(document.body.textContent).toContain("Also set: to Zürich (ZH)");
  expect(screen.getByRole("button", { name: "Find rides" })).toBeTruthy();
  await options();
  expect(screen.getByRole<HTMLInputElement>("combobox", { name: "Destination" }).value).toBe(
    "Zürich (ZH)",
  );
  await fireEvent.input(screen.getByLabelText("With a full tank, km"), { target: { value: "5" } });
  await options();
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  await vi.waitFor(() => expect(document.activeElement?.id).toBe("full")); // The full view is back.
});

test("FR52, QR18, QR19: the simple view leaves out options, but no danger", async () => {
  const icy: Forecast = { ...FORECAST, is_old: true, parts: [{ ...PART, ice: true }] };
  const one = { metres: 5000, updated: "2027-07-03T06:00:00Z", is_part_time: false };
  const disruptions = (["hazard", "works", "jam"] as const).map((kind) => ({ ...one, kind }));
  const place = { kind: "fuel", name: "Avia", lon: 8.6, lat: 47.3, metres: 9000 };
  const places = [{ ...place, opening_hours: null, is_open: null }] as Loop["places"];
  const loop: Loop = { ...LOOP, forecast: icy, disruptions, places };
  answers["/api/suggestions"] = () => Response.json({ ...FOUND, loops: [loop] });
  await findLoops();
  await openLoop();
  const titles = () =>
    [...document.querySelectorAll(".ride strong")].map((one) => text(one).trim());
  const full = titles();
  expect(full).toEqual(expect.arrayContaining(["Roadworks", "Traffic jam", "Disruption"]));
  expect(screen.getByRole("button", { name: /^Fuel and rest stops/ })).toBeTruthy();
  await fewer(); // In the settings, so the ride stays open.
  expect(titles()).toEqual(full.filter((title) => !/works|jam/.test(title)));
  expect(titles().join()).toMatch(/Ice possible.*Pass status unknown/);
  expect(titles().join()).toMatch(/Old forecast/i);
  expect(screen.queryByRole("button", { name: /^Fuel and rest stops/ })).toBeNull();
  await fireEvent.click(screen.getByRole("button", { name: "Save GPX file" }));
  expect(await screen.findByRole("dialog")).toBeTruthy(); // The question before saving
});

const isSimpleView = () =>
  screen.getByRole<HTMLInputElement>("radio", { name: "Simple", hidden: true }).checked;

/** The switch in the settings, which works beside every screen. */
const fewer = () => fireEvent.click(screen.getByRole("radio", { name: "Simple", hidden: true }));

test("FR52, QR18: what only the full view can control doesn't stay behind", async () => {
  answers["/api/radar"] = () =>
    Response.json({
      measured: new Date().toISOString(),
      is_old: false,
      image: "data:image/png;base64,",
      corners: [],
      steps: [],
    });
  render(App);
  await chooseZurich();
  await fireEvent.click(screen.getByRole("button", { name: "Rain" }));
  await screen.findByText(/^Rain: measured/);
  await fireEvent.click(screen.getByRole("radio", { name: "A to B" }));
  await fireEvent.input(screen.getByRole("combobox", { name: "Destination" }), {
    target: { value: "Bern, Bundes" },
  });
  await fewer();
  expect(screen.queryByText(/^Rain: measured/)).toBeNull();
  expect(screen.queryByRole("combobox", { name: "Destination" })).toBeNull();
  // A tap on the map now means the start.
  expect(screen.getByText("Or tap the map.").id).toBe("start-help");
  await fireEvent.click(document.getElementById("options")!);
  expect(screen.getByRole("button", { name: "Rain", pressed: false })).toBeTruthy();
  const typed = screen.getByRole<HTMLInputElement>("combobox", { name: "Destination" });
  expect(typed.value).toBe("Bern, Bundes"); // Also what wasn't chosen yet
});

test("FR52: an own ride opens in the simple view, without the waypoints and Google Maps", async () => {
  await findLoops();
  await openLoop();
  await fireEvent.click(screen.getByRole("button", { name: "Edit waypoints" }));
  await screen.findByRole("combobox", { name: "Add a waypoint" });
  await fewer();
  expect(screen.queryByRole("combobox", { name: "Add a waypoint" })).toBeNull();
  expect(screen.getByRole("heading", { name: "Klausen" })).toBeTruthy();
  answers["/api/meeting"] = () => Response.json([]);
  await fireEvent.click(screen.getByRole("button", { name: "Share" }));
  await screen.findByRole("button", { name: "Save shared GPX" });
  expect(screen.queryByText("Google Maps")).toBeNull();
});

test("FR52: beside a ride, the simple view names what that ride was made with", async () => {
  render(App);
  await chooseZurich();
  await fireEvent.click(screen.getByLabelText("Motorways"));
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  await screen.findByRole("heading", { name: "One ride fits your day" });
  await fireEvent.click(screen.getByRole("button", { name: "Delete everything", hidden: true }));
  await fireEvent.click(screen.getByRole("button", { name: "Yes, delete it all", hidden: true }));
  expect(isSimpleView()).toBe(true);
  expect(text(document.querySelector(".summary")!)).toContain("Also set: motorways");
});

test("FR52: after deleting everything, a tap on the map means the start again", async () => {
  render(App);
  await chooseZurich();
  await fireEvent.click(screen.getByRole("radio", { name: "A to B" }));
  screen.getByRole("combobox", { name: "Destination" }).focus();
  await tick();
  expect(screen.getByText("Or tap the map.").id).toBe("destination-help");
  await fireEvent.click(screen.getByLabelText("Motorways"));
  await fireEvent.input(screen.getByRole("combobox", { name: "Destination" }), {
    target: { value: "Zürich" },
  });
  await fireEvent.click(await screen.findByRole("option", { name: "Zürich (ZH)" }));
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  await fireEvent.click(await screen.findByRole("button", { name: "Change" }));
  await fireEvent.click(screen.getByRole("button", { name: "Delete everything", hidden: true }));
  await fireEvent.click(screen.getByRole("button", { name: "Yes, delete it all", hidden: true }));
  expect(screen.getByText("Or tap the map.").id).toBe("start-help");
});

test("FR53: the shadows are for the arrival at the place that the rider points at, otherwise for now", async () => {
  const asked: number[] = [];
  let answer = () => {};
  vi.stubGlobal(
    "Worker",
    class {
      onmessage?: (event: unknown) => void;
      postMessage(data: unknown) {
        if (!Array.isArray(data)) return;
        asked.push(data[0]);
        answer = () => this.onmessage?.({ data: null }); // Night, because jsdom has no canvas.
      }
      terminate() {}
    },
  );
  HTMLCanvasElement.prototype.getContext = (() => null) as never;
  answers["/api/heights"] = () => new Response(new ArrayBuffer(8));
  await findLoops();
  await fireEvent.click(await screen.findByRole("button", { name: "Mountain shadows" }));
  await vi.waitFor(() => expect(asked).toHaveLength(1));
  expect(Math.abs(asked[0]! - Date.now())).toBeLessThan(5 * 60_000);
  answer();
  expect(await screen.findByText(/^Now, \d\d:\d\d\.$/)).toBeTruthy();
  const place = screen.getByRole("slider", { name: "Place along the ride" });
  await fireEvent.input(place, { target: { value: "50" } });
  await vi.waitFor(() => expect(asked).toHaveLength(2));
  expect(new Date(asked[1]!).toISOString()).toBe("2027-07-03T09:30:00.000Z"); // 10:30 to 12:30
  // The rider is gone before the picture is ready. Its label still says what it shows.
  await fireEvent.blur(place);
  answer();
  expect(await screen.findByText("Arrival around 11:30, Sat 3 Jul.")).toBeTruthy();
  await vi.waitFor(() => expect(asked).toHaveLength(3));
  // Nothing of it stays in the simple view.
  await fewer();
  expect(screen.queryByRole("button", { name: "Mountain shadows" })).toBeNull();
});

test("FR53, QR9: without the heights, the app says so and everything else works", async () => {
  vi.stubGlobal(
    "Worker",
    class {
      terminate() {}
    },
  );
  HTMLCanvasElement.prototype.getContext = (() => null) as never;
  answers["/api/heights"] = () => new Response("", { status: 503 });
  await findLoops();
  await fireEvent.click(await screen.findByRole("button", { name: "Mountain shadows" }));
  expect(await screen.findByText("Shadows: not available right now.")).toBeTruthy();
});

/** One picture for each hour that was asked for. Its content is the hour. */
const forecastOf = (states: Record<string, string> = {}) =>
  (answers["/api/rain-forecast"] = (_: unknown, url: string) => {
    const query = new URL(url, "http://dryline").searchParams;
    const hours = [];
    for (
      let at = Date.parse(query.get("from")!);
      at <= Date.parse(query.get("to")!);
      at += 3600_000
    ) {
      const start = new Date(at).toISOString();
      const state = states[start.slice(11, 13)] ?? "new";
      const run = state === "unknown" ? null : new Date().toISOString();
      hours.push({ start, state, run, checked: run, image: start });
    }
    return Response.json({ hours, corners: [], steps: [{ from: 0.1, colour: "#a9c4e8" }] });
  });

test("FR54: the rain is the forecast for the arrival at the place that the rider points at, otherwise the radar", async () => {
  answers["/api/radar"] = radarFrom(5);
  forecastOf();
  await findLoops();
  await fireEvent.click(await screen.findByRole("button", { name: "Rain" }));
  await screen.findByText(/^Rain: measured/);
  expect(screen.getByText(/^Now, \d\d:\d\d\.$/)).toBeTruthy();
  const place = screen.getByRole("slider", { name: "Place along the ride" });
  await fireEvent.input(place, { target: { value: "50" } }); // 10:30 to 12:30
  expect(await screen.findByText(/^Rain: forecast from \d\d:\d\d for 11:00–12:00\./)).toBeTruthy();
  expect(screen.getByText("Arrival around 11:30, Sat 3 Jul.")).toBeTruthy();
  await fireEvent.blur(place);
  expect(await screen.findByText(/^Rain: measured/)).toBeTruthy();
});

test("FR54, QR18: an hour without a forecast is never the radar, and an old one says so", async () => {
  answers["/api/radar"] = radarFrom(5);
  forecastOf({ "09": "unknown" });
  await findLoops();
  await fireEvent.click(await screen.findByRole("button", { name: "Rain" }));
  const point = (value: string) =>
    fireEvent.input(screen.getByRole("slider", { name: "Place along the ride" }), {
      target: { value },
    });
  await point("50");
  expect(await screen.findByText("Rain: no forecast for 11:00–12:00.")).toBeTruthy();
  expect(screen.queryByText(/measured/)).toBeNull();
  await fireEvent.click(screen.getByRole("button", { name: "Rain" }));
  forecastOf({ "09": "old" });
  await fireEvent.click(screen.getByRole("button", { name: "Rain" }));
  expect(
    await screen.findByText(/^Rain: old forecast from \d\d:\d\d for 11:00–12:00\./),
  ).toBeTruthy();
  await fireEvent.click(screen.getByRole("button", { name: "Rain" }));
  answers["/api/rain-forecast"] = () => new Response(null, { status: 503 });
  await fireEvent.click(screen.getByRole("button", { name: "Rain" }));
  expect(await screen.findByText("Rain: the forecast isn't available right now.")).toBeTruthy();
});

test("FR54, QR11: the server gets the time of the whole ride once, not the place", async () => {
  answers["/api/radar"] = radarFrom(5);
  forecastOf();
  await findLoops();
  await fireEvent.click(await screen.findByRole("button", { name: "Rain" }));
  const place = screen.getByRole("slider", { name: "Place along the ride" });
  for (const value of ["10", "50", "90"]) await fireEvent.input(place, { target: { value } });
  await screen.findByText(/^Rain: forecast from/);
  const urls = asked.map(({ url }) => url).filter((url) => url.startsWith("/api/rain-forecast"));
  expect(urls).toHaveLength(1);
  expect(urls[0]).toMatch(/^[^?]+\?from=2027-07-03T\d\d:00:00.000Z&to=2027-07-03T\d\d:00:00.000Z$/);
});

test("FR52, QR18: a radar image that arrives after its switch is gone doesn't appear", async () => {
  let answer = (_: Response) => {};
  answers["/api/radar"] = () => new Promise<Response>((resolve) => (answer = resolve)) as never;
  const images: unknown[] = [];
  const { unmount } = render(Rain, {
    get picture() {
      return null;
    },
    set picture(value) {
      images.push(value);
    },
    told: "",
    steps: [],
    time: Date.now(),
    isArrival: false,
    ride: null,
  });
  await fireEvent.click(screen.getByRole("button", { name: "Rain" }));
  await tick();
  unmount();
  images.length = 0;
  answer(Response.json({ measured: new Date().toISOString(), is_old: false }));
  await new Promise((resolve) => setTimeout(resolve, 20));
  expect(images).toEqual([]);
});

/** The width of the panel, as the styles get it. */
const panel = () =>
  document.querySelector<HTMLElement>(".app")!.style.getPropertyValue("--panel") || null;
const handle = () => screen.getByRole("button", { name: /^(Hide panel|Show panel: )/ });
const isHidden = () => handle().getAttribute("aria-expanded") === "false";

const FINGER = { isPrimary: true, buttons: 1 };
/** The rider holds the handle 10 px from its edge, and lets it go somewhere else. */
async function drag(...to: number[]) {
  await fireEvent.pointerDown(handle(), { ...FINGER, clientX: 10 });
  for (const x of to) await fireEvent.pointerMove(handle(), { ...FINGER, clientX: x + 10 });
  await fireEvent.pointerUp(handle(), { isPrimary: true });
  await fireEvent.click(handle(), { detail: 1 }); // Browsers send it after a drag too.
}

beforeEach(() => {
  HTMLElement.prototype.setPointerCapture = () => {};
  window.innerWidth = 1400;
});

test("QR17: the panel is as wide as the rider drags it, within limits, and keeps that", async () => {
  const { unmount } = render(App);
  expect(panel()).toBeNull(); // As the styles have it
  await drag(400, 500);
  expect([panel(), isHidden()]).toEqual(["clamp(320px, 500px, 640px)", false]);
  await drag(900);
  expect(panel()).toContain("640px, 640px");
  await drag(200);
  expect(panel()).toContain("320px, 320px");
  await drag(480);
  unmount();
  window.innerWidth = 900; // The kept width no longer fits.
  const { unmount: leave } = render(App);
  expect(panel()).toBe("clamp(320px, 480px, 450px)");
  leave();
  window.innerWidth = 740; // The width that it has at first is more than half. It stays possible.
  render(App);
  expect(panel()).toBe("clamp(320px, 480px, 416px)");
  cleanup();
  document.documentElement.style.fontSize = "18px"; // Large text
  render(App);
  expect(panel()).toBe("clamp(320px, 480px, 468px)");
  document.documentElement.style.fontSize = "";
});

test("QR17: pulled far to the left or clicked, the panel hides, and comes back as it was", async () => {
  const { unmount } = render(App);
  await drag(500);
  await drag(300, 100);
  expect([panel(), isHidden()]).toEqual(["clamp(320px, 500px, 640px)", true]);
  await drag(450);
  expect([panel(), isHidden()]).toEqual(["clamp(320px, 450px, 640px)", false]);
  await fireEvent.click(handle(), { detail: 1 });
  expect([panel(), isHidden()]).toEqual(["clamp(320px, 450px, 640px)", true]);
  await fireEvent.click(handle(), { detail: 1 });
  expect(isHidden()).toBe(false);
  await drag(100);
  unmount();
  render(App); // Planning starts in the panel, so it is open again.
  expect([panel(), isHidden()]).toEqual(["clamp(320px, 450px, 640px)", false]);
});

test("QR6: the panel works with keys, and its width is deleted with everything else", async () => {
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(416);
  render(App);
  await tick();
  await fireEvent.keyDown(handle(), { key: "ArrowRight" });
  expect(panel()).toContain("448px");
  await fireEvent.keyDown(handle(), { key: "ArrowRight" }); // Before the browser has laid it out
  expect(panel()).toContain("480px");
  await fireEvent.keyDown(handle(), { key: "ArrowLeft" });
  expect(panel()).toContain("448px");
  await fireEvent.keyDown(handle(), { key: "ArrowLeft", altKey: true }); // Back in the browser
  expect(panel()).toContain("448px");
  // A drag whose click never comes
  await fireEvent.pointerDown(handle(), { ...FINGER, clientX: 10 });
  await fireEvent.pointerMove(handle(), { ...FINGER, clientX: 500 });
  await fireEvent.pointerUp(handle(), { isPrimary: true });
  await fireEvent.click(handle()); // Enter
  expect(isHidden()).toBe(true);
  await fireEvent.click(handle());
  expect(isHidden()).toBe(false);
  expect(localStorage.getItem("dryline-panel")).toBe("490");
  for (const name of ["Delete everything", "Yes, delete it all"])
    await fireEvent.click(screen.getByRole("button", { name, hidden: true }));
  expect(panel()).toBeNull();
  expect(localStorage.getItem("dryline-panel")).toBeNull();
  vi.restoreAllMocks();
});

test("QR6, QR18: the hidden panel says what is behind it, and opens for everything new", async () => {
  await findLoops();
  await screen.findByRole("heading", { name: "One ride fits your day" });
  await vi.waitFor(() => expect(screen.queryByText(/Looking for more/)).toBeNull());
  await fireEvent.click(handle());
  expect(handle().getAttribute("aria-label")).toBe("Show panel: Klausen, 1 warning");
  expect(isHidden()).toBe(true);
  // The next search fails.
  answers["/api/suggestions"] = () => new Response(null, { status: 500 });
  await fireEvent.click(screen.getByRole("button", { name: "Change" }));
  expect(isHidden()).toBe(false);
  let fail = () => {};
  answers["/api/suggestions"] = () =>
    new Promise((resolve) => (fail = () => resolve(new Response(null, { status: 500 }))));
  await fireEvent.click(handle());
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  expect(isHidden()).toBe(false);
  await fireEvent.click(handle());
  expect(isHidden()).toBe(true);
  fail();
  expect(await screen.findByRole("alert")).toBeTruthy();
  expect(isHidden()).toBe(false);
});

test("QR18: the hidden panel opens when the rider chooses another ride on the map", async () => {
  const other = { ...LOOP, id: "other", name: "Other" };
  answers["/api/suggestions"] = () => Response.json({ ...FOUND, loops: [LOOP, other] });
  await findLoops();
  await screen.findByRole("heading", { name: "2 rides fit your day" });
  await vi.waitFor(() => expect(screen.queryByText(/Looking for more/)).toBeNull());
  for (const [open, next] of [
    [false, other],
    [true, LOOP],
  ] as const) {
    if (open) await fireEvent.click(document.getElementById("open-other")!);
    await fireEvent.click(handle());
    expect(isHidden()).toBe(true);
    onMap.onselect!(next);
    await vi.waitFor(() => expect(isHidden()).toBe(false));
  }
});

test("QR18: the hidden panel opens when the search ends, and for an error that comes late", async () => {
  let end = () => {};
  answers["/api/generated"] = () => new Promise((done) => (end = () => done(Response.json(NONE))));
  await findLoops();
  await screen.findByText("Looking for more rides…");
  await fireEvent.click(handle());
  expect(isHidden()).toBe(true);
  end();
  await vi.waitFor(() => expect(isHidden()).toBe(false));
  let fail = () => {};
  const getCurrentPosition = (_: unknown, failed: () => void) => (fail = failed);
  vi.stubGlobal("navigator", { geolocation: { getCurrentPosition } });
  await fireEvent.click(screen.getByRole("button", { name: "Change" }));
  await fireEvent.click(screen.getByRole("button", { name: /location/ }));
  await fireEvent.click(handle());
  expect(isHidden()).toBe(true);
  fail();
  await vi.waitFor(() => expect(isHidden()).toBe(false));
});

test("QR18: the hidden panel opens for what became of saving a ride", async () => {
  let fail = () => {};
  vi.stubGlobal("caches", { open: () => new Promise((_, failed) => (fail = failed)) });
  vi.stubGlobal("navigator", { serviceWorker: { controller: {} } });
  await findLoops();
  await openLoop();
  await fireEvent.click(await screen.findByRole("button", { name: "Save on this device" }));
  expect(screen.getByText(/^Saved. Loading the map/)).toBeTruthy();
  await fireEvent.click(handle());
  expect(isHidden()).toBe(true);
  fail();
  await screen.findByText(/^Saved, but the map/);
  expect(isHidden()).toBe(false);
});

test("QR17: only the finger that holds the handle moves it, and only while it is held", async () => {
  render(App);
  await fireEvent.pointerDown(handle(), { ...FINGER, clientX: 10 });
  await fireEvent.pointerMove(handle(), { ...FINGER, clientX: 510 });
  await fireEvent.pointerDown(handle(), { buttons: 1, clientX: 40 }); // Another finger
  await fireEvent.pointerMove(handle(), { buttons: 1, clientX: 610 });
  expect(panel()).toContain("500px");
  await fireEvent.pointerUp(handle());
  await fireEvent.pointerMove(handle(), { ...FINGER, clientX: 530 });
  expect(panel()).toContain("520px");
  // The phone was turned, so nobody told that the finger is gone. Then comes a mouse.
  await fireEvent.pointerMove(handle(), { isPrimary: true, buttons: 0, clientX: 600 });
  expect(panel()).toContain("520px");
});

test("QR18: the hidden panel opens when its forecast gets old", async () => {
  await findLoops();
  await screen.findByRole("heading", { name: "One ride fits your day" });
  await vi.waitFor(() => expect(screen.queryByText(/Looking for more/)).toBeNull());
  await fireEvent.click(handle());
  vi.useFakeTimers({ toFake: ["Date"], now: Date.parse(FORECAST.fetched!) + 4 * 3600_000 });
  await fireEvent(document, new Event("visibilitychange"));
  expect(handle().getAttribute("aria-label")).toBe("Hide panel");
  vi.useRealTimers();
});

test("QR18: the hidden panel opens for an error while sharing, which another ride doesn't show", async () => {
  await findLoops();
  await openLoop();
  let fail = () => {};
  answers["/api/shared-stops"] = () =>
    new Promise((done) => (fail = () => done(new Response(null, { status: 500 }))));
  await fireEvent.click(screen.getByRole("button", { name: "Share" }));
  await vi.waitFor(() => expect(sent("/api/shared-stops")).toHaveLength(1));
  await fireEvent.click(handle());
  expect(isHidden()).toBe(true);
  fail();
  await vi.waitFor(() => expect(isHidden()).toBe(false));
  expect(screen.getByRole("alert")).toBeTruthy();
  await fireEvent.click(screen.getByRole("button", { name: "Close" }));
  answers["/api/shared-stops"] = () =>
    Response.json({ proposed: [], stops: [], seconds_to_meeting: null });
  await fireEvent.click(screen.getByRole("button", { name: "Share" }));
  expect(screen.queryByRole("alert")).toBeNull();
});

test("FR1, QR6: a slider sets the longest riding time, from 2 to 12 hours in half hours", async () => {
  render(App);
  const slider = screen.getByRole<HTMLInputElement>("slider", { name: "Ride at most" });
  expect([slider.min, slider.max, slider.step, slider.value]).toEqual(["120", "720", "30", "360"]);
  expect(slider.getAttribute("aria-valuetext")).toBe("6 h");
  await fireEvent.input(slider, { target: { value: "450" } });
  expect(slider.getAttribute("aria-valuetext")).toBe("7 h 30 min");
  expect(screen.getByText("7 h 30 min")).toBeTruthy();
  await chooseZurich();
  await fireEvent.click(screen.getByRole("button", { name: "Find rides" }));
  await vi.waitFor(() => expect(sent("/api/suggestions")).toHaveLength(1));
  expect(sent("/api/suggestions").at(-1)).toMatchObject({ max_riding_minutes: 450 });
});

test("QR17: a phone held upright has no handle", async () => {
  isDesktop = false;
  render(App);
  expect(screen.queryByRole("button", { name: "Hide panel" })).toBeNull();
});

const stamp = (name: string) => screen.getByRole("button", { name });
const openPassport = () => fireEvent.click(screen.getByRole("button", { name: "Your passport" }));

test("FR58: a stamp stays in its place until the view changes, and is kept on the device", async () => {
  await findLoops();
  await screen.findByRole("heading", { name: "One ride fits your day" });
  await openPassport();
  await vi.waitFor(() => expect(document.activeElement?.id).toBe("passport-title"));
  expect(screen.queryByRole("heading", { name: "One ride fits your day" })).toBeNull();
  expect(screen.queryByRole("heading", { name: "Keep a copy" })).toBeNull(); // Nothing to copy yet
  const map = screen.getByRole("img", { name: /^Map of Switzerland. 0 of/ });
  await fireEvent.input(screen.getByLabelText("Find a pass"), { target: { value: "flue" } });
  await fireEvent.click(stamp("Flüela"));
  expect(stamp("Flüela").getAttribute("aria-pressed")).toBe("true");
  expect(document.body.textContent).toMatch(/1 of \d+ ridden/);
  expect(map.getAttribute("aria-label")).toContain("1 of");
  expect(map.querySelectorAll("circle.ridden")).toHaveLength(1);
  expect(screen.getByRole("button", { name: "Copy my passport link" })).toBeTruthy();
  expect(JSON.parse(localStorage.getItem("dryline-passport")!)).toEqual(["flueela"]);
  await fireEvent.click(stamp("Flüela"));
  expect(JSON.parse(localStorage.getItem("dryline-passport")!)).toEqual([]);
  await fireEvent.click(stamp("Flüela"));

  await fireEvent.click(screen.getByRole("radio", { name: "Ridden" }));
  await fireEvent.click(stamp("Flüela"));
  expect(stamp("Flüela").getAttribute("aria-pressed")).toBe("false");
  await fireEvent.click(stamp("Flüela"));
  await fireEvent.click(screen.getByRole("radio", { name: /^To ride/ }));
  await fireEvent.input(screen.getByLabelText("Find a pass"), { target: { value: "flue" } });
  expect(screen.queryByRole("button", { name: "Flüela" })).toBeNull();
  expect(document.body.textContent).toContain("You have already ridden Flüela.");

  // Nothing else has changed.
  await fireEvent.click(screen.getByRole("button", { name: "Back" }));
  await vi.waitFor(() => expect(document.activeElement?.id).toBe("passport"));
  expect(screen.getByRole("heading", { name: "One ride fits your day" })).toBeTruthy();
});

test("FR58: opening a passport link only adds passes, and once", async () => {
  localStorage.setItem("dryline-passport", '["klausen","dropped"]');
  location.hash = toPassportLink(["klausen", "furka"], "").slice(1);
  render(App);
  expect(await screen.findByRole("heading", { name: "Your passport" })).toBeTruthy();
  expect(document.body.textContent).toMatch(/2 of \d+ ridden\. 1 pass added/);
  const kept = () => JSON.parse(localStorage.getItem("dryline-passport")!);
  expect(kept()).toEqual(["klausen", "dropped", "furka"]); // Also one that this version doesn't know
  expect(location.hash).toBe("");
  location.hash = "#passes=1.Aw.wrong";
  expect((await screen.findByRole("alert")).textContent).toContain("link is damaged");
  expect(kept()).toHaveLength(3);
});

test("FR58, QR9: without storage, the app says that the stamps will be gone", async () => {
  render(App);
  await openPassport();
  const full = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new DOMException("full");
  });
  await fireEvent.click(stamp("Albula"));
  full.mockRestore();
  expect(screen.getByRole("alert").textContent).toContain("doesn't keep your passes");
  expect(stamp("Albula").getAttribute("aria-pressed")).toBe("true");
});

const load = (content: string) =>
  fireEvent.change(screen.getByLabelText("Load a copy"), {
    target: { files: [new File([content], "dryline-my-data.json")] },
  });

test("FR29, FR58: a saved copy brings back rides, passes, and settings, and drops nothing", async () => {
  await findLoops();
  await openLoop();
  await fireEvent.click(await screen.findByRole("button", { name: "Save on this device" }));
  localStorage.setItem("dryline-passport", '["klausen","furka"]');
  localStorage.setItem(
    "dryline-preferences",
    JSON.stringify({ ...DEFAULT_PREFERENCES, riding: 240 }),
  );
  const copy = everything();
  cleanup();

  // On another device, with another ride and pass
  const [ride] = JSON.parse(localStorage.getItem("dryline-rides")!);
  localStorage.clear();
  localStorage.setItem("dryline-rides", JSON.stringify([{ ...ride, id: "other", name: "Other" }]));
  localStorage.setItem("dryline-passport", '["susten","klausen"]');
  render(App);
  await load(copy);
  expect(await screen.findByText("Added 1 ride and 1 pass.")).toBeTruthy();
  expect(loadRides().map(({ name }) => name)).toEqual(["Other", "Klausen"]);
  expect(loadStamps()).toEqual(["susten", "klausen", "furka"]);
  expect(loadPreferences().riding).toBe(240);
  expect(screen.getByRole("button", { name: /^Klausen 200 km/ })).toBeTruthy();
  await load(copy);
  expect(await screen.findByText("Added 0 rides and 0 passes.")).toBeTruthy();
});

test("FR29, QR14: a damaged, foreign, or too large copy changes nothing", async () => {
  await findLoops();
  await openLoop();
  await fireEvent.click(await screen.findByRole("button", { name: "Save on this device" }));
  const good = JSON.parse(everything());
  const before = JSON.stringify(localStorage);
  const bad = (change: (copy: typeof good) => void) => {
    const copy = structuredClone(good);
    change(copy);
    return JSON.stringify(copy);
  };
  for (const content of [
    "",
    "[]",
    "null",
    "{}",
    JSON.stringify(good).slice(0, -9),
    bad((copy) => (copy.rides = [{}])),
    bad((copy) => delete copy.rides[0].found.loops[0].forecast.parts[0].ice),
    bad((copy) => (copy.rides[0].found.loops = [])),
    bad((copy) => (copy.rides[0].found.loops[0].line[0] = [8, 470])),
    bad((copy) => (copy.rides[0].plan = null)),
    bad((copy) => (copy.preferences.breaks = "<b>")),
    bad((copy) => (copy.passes = [{}])),
    ...[{ lon: undefined }, { date: null }, { status: "open" }].map((wrong) =>
      bad((copy) => (copy.rides[0].found.passes_closed = [{ ...SHUT, ...wrong }])),
    ),
    bad((copy) => (copy.rides[0].plan.ride.includeClosed = "yes")),
    bad((copy) => (copy.view = "other")),
    bad((copy) => copy.rides[0].found.loops[0].passes.push(copy.rides[0].found.loops[0].passes[0])),
    bad((copy) => (copy.rides[0].plan.own.notes = ["Same", "Same"])),
    bad((copy) => Object.assign(copy.rides[0], { plan: null, hash: "#other" })),
  ]) {
    await load(content);
    const alert = await screen.findByText(/isn't a copy from Dryline, or it is damaged/);
    expect(JSON.stringify(localStorage), content.slice(0, 80)).toBe(before);
    alert.remove(); // The next one has to say it again.
    cleanup();
    render(App);
  }
  await load(" ".repeat(10_000_001));
  expect(await screen.findByText(/too large. The limit is 10 MB/)).toBeTruthy();
});

test("FR29, QR9: without room for all of a copy, everything stays as it was", async () => {
  await findLoops();
  await openLoop();
  await fireEvent.click(await screen.findByRole("button", { name: "Save on this device" }));
  localStorage.setItem("dryline-passport", '["klausen"]');
  const copy = { ...JSON.parse(everything()), passes: ["furka"], view: "simple" };
  const before = { ...localStorage };
  const real = Storage.prototype.setItem;
  const full = vi.spyOn(Storage.prototype, "setItem").mockImplementation(function (
    this: Storage,
    key: string,
    value: string,
  ) {
    if (key === "dryline-view" && value === '"simple"') throw new DOMException("full");
    real.call(this, key, value);
  });
  await load(JSON.stringify(copy));
  expect(await screen.findByText(/no room for the copy, so nothing was added/)).toBeTruthy();
  full.mockRestore();
  expect({ ...localStorage }).toEqual(before);
});

test("FR58, FR27, FR29: a passport link over a shared ride leaves the ride as it was", async () => {
  answerOwnRides();
  location.hash = new URL(toLink(LINK, "https://x.ch/")).hash;
  const { hash } = location;
  render(App);
  await screen.findByRole("heading", { name: "Sunday ride" });
  location.hash = toPassportLink(["furka"], "").slice(1);
  await screen.findByRole("heading", { name: "Your passport" });
  expect(location.hash).toBe(hash);
  await openPassport();
  await fireEvent.click(await screen.findByRole("button", { name: "Save on this device" }));
  expect(loadRides().map((ride) => [ride.id, ride.hash, ride.isFavourite])).toEqual([
    [hash, hash, true],
  ]);
  const copy = everything();
  localStorage.clear();
  await load(copy);
  expect(await screen.findByText(/^Added 1 ride and/)).toBeTruthy();
  location.hash = "";
});

test("FR29: a ride saved in the copy is a saved one again, and its settings are the usual ones", async () => {
  await findLoops();
  await openLoop();
  await fireEvent.click(await screen.findByRole("button", { name: "Save on this device" }));
  const copy = JSON.parse(everything());
  copy.rides[0].name = "My name for it";
  copy.preferences = DEFAULT_PREFERENCES;
  cleanup();
  const [ride] = loadRides();
  localStorage.setItem("dryline-rides", JSON.stringify([{ ...ride, isFavourite: false }]));
  const wet = { ...DEFAULT_PREFERENCES, limits: { ...DEFAULT_PREFERENCES.limits, rain: 5 } };
  localStorage.setItem("dryline-preferences", JSON.stringify(wet));
  render(App);
  await load(JSON.stringify(copy));
  expect(await screen.findByText("Added 1 ride and 0 passes.")).toBeTruthy();
  expect(loadRides().map((one) => [one.name, one.isFavourite])).toEqual([["My name for it", true]]);
  expect(loadPreferences()).toEqual(DEFAULT_PREFERENCES);
});

test("FR29: a copy from an older version brings what it has", async () => {
  localStorage.setItem("dryline-passport", '["klausen"]');
  localStorage.setItem("dryline-panel", "500");
  const { rides, preferences, panel } = JSON.parse(everything());
  localStorage.setItem("dryline-panel", "450");
  render(App);
  await load(JSON.stringify({ rides, preferences }));
  expect(await screen.findByText("Added 0 rides and 0 passes.")).toBeTruthy();
  expect(loadStamps()).toEqual(["klausen"]);
  expect(localStorage.getItem("dryline-view")).toBe('"full"');
  expect(localStorage.getItem("dryline-panel")).toBe("450");
  await load(JSON.stringify({ rides, preferences, panel }));
  await vi.waitFor(() => expect(localStorage.getItem("dryline-panel")).toBe("500"));
});

test("FR58, FR29: everything can be saved or deleted if there are only stamps", async () => {
  localStorage.setItem("dryline-passport", '["klausen"]');
  render(App);
  await openPassport();
  expect(document.body.textContent).toMatch(/1 of \d+ ridden/);
  expect(screen.getByRole("button", { name: "Save a copy", hidden: true })).toBeTruthy();
  await fireEvent.click(screen.getByRole("button", { name: "Delete everything", hidden: true }));
  await fireEvent.click(screen.getByRole("button", { name: "Yes, delete it all", hidden: true }));
  expect(document.body.textContent).toMatch(/0 of \d+ ridden/);
  expect(localStorage.getItem("dryline-passport")).toBeNull();
});

test("FR58, FR29: another tab brings its stamps and rides, but removes no unsaved stamp", async () => {
  await findLoops();
  await openLoop();
  await fireEvent.click(await screen.findByRole("button", { name: "Save on this device" }));
  const rides = localStorage.getItem("dryline-rides")!;
  cleanup();
  localStorage.removeItem("dryline-rides");
  render(App);
  const changed = (key: string) => fireEvent(window, new StorageEvent("storage", { key }));
  localStorage.setItem("dryline-rides", rides);
  await changed("dryline-rides");
  expect(await screen.findByRole("button", { name: /^Klausen 200 km/ })).toBeTruthy();

  await openPassport();
  const full = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new DOMException("full");
  });
  await fireEvent.click(stamp("Albula"));
  full.mockRestore();
  await changed("theme");
  expect(document.body.textContent).toMatch(/1 of \d+ ridden/);
  localStorage.setItem("dryline-passport", '["klausen","furka"]');
  await changed("dryline-passport");
  expect(document.body.textContent).toMatch(/2 of \d+ ridden/);
});

test("FR58: the passport makes room for what is chosen on the map or opened from a link", async () => {
  answerOwnRides();
  await findLoops();
  await openPassport();
  onMap?.onselect?.(LOOP);
  expect(await screen.findByRole("heading", { name: "One ride fits your day" })).toBeTruthy();
  await openPassport();
  onMap?.onpick([8.5, 47.4]);
  expect(await screen.findByRole("heading", { name: "One ride fits your day" })).toBeTruthy();
  await openPassport();
  location.hash = new URL(toLink(LINK, "https://x.ch/")).hash;
  expect(await screen.findByRole("heading", { name: "Sunday ride" })).toBeTruthy();
  location.hash = "";
});

test("FR58, QR18: a link's message brings back the hidden panel, and is gone after a tap", async () => {
  render(App);
  await openPassport();
  await fireEvent.click(await screen.findByRole("button", { name: "Hide panel" }));
  location.hash = "#passes=1.Aw.wrong";
  expect((await screen.findByRole("alert")).textContent).toContain("link is damaged");
  expect(await screen.findByRole("button", { name: "Hide panel" })).toBeTruthy();
  location.hash = toPassportLink(["albula"], "").slice(1);
  expect(await screen.findByText(/1 pass added/)).toBeTruthy();
  await fireEvent.click(screen.getByRole("radio", { name: "Ridden" }));
  await fireEvent.click(stamp("Albula"));
  expect(screen.queryByText(/1 pass added/)).toBeNull();
});

const kind = (name: string) => fireEvent.click(screen.getByRole("radio", { name }));
async function choosePass(text: string, name = text) {
  const field = screen.getByRole("combobox", { name: "Passes, in any order" });
  await fireEvent.input(field, { target: { value: text } });
  await fireEvent.click(await screen.findByRole("option", { name }));
}
const chosenPasses = () =>
  screen.queryAllByRole("button", { name: /^Remove / }).map((one) => text(one).trim());
const OVER: Loop = {
  ...MADE,
  id: "passes-1",
  name: "Susten \u2013 Grimsel",
  missing: ["Furka"],
  also: ["Br\u00fcnig"],
};
const search = () => fireEvent.click(screen.getByRole("button", { name: "Find rides" }));

test("FR62: the rider chooses passes in the field, and gets rides over them", async () => {
  answers["/api/generated"] = () =>
    Response.json({
      ...NONE,
      loops: [OVER],
      needed: { riding_seconds: 9.5 * 3600, break_seconds: 3600 },
      has_others: true,
    });
  render(App);
  await kind("Passes");
  await chooseZurich();
  expect(screen.queryByRole("button", { name: "Surprise me" })).toBeNull();
  await search();
  expect(screen.getByRole("alert").textContent).toMatch(/Choose at least one pass/);
  await vi.waitFor(() => expect(document.activeElement?.id).toBe("passes"));
  await choosePass("sust", "Susten");
  expect(screen.queryByRole("alert")).toBeNull();
  await choosePass("Grimsel");
  await choosePass("Furka");
  expect(chosenPasses()).toEqual(["Susten", "Grimsel", "Furka"]);
  expect(screen.getByText(/Furka added\. 3 of up to 12 chosen/)).toBeTruthy();

  await search();
  await screen.findByRole("heading", { name: "One ride fits your day" });
  expect(sent("/api/suggestions")).toEqual([]); // None picked by hand
  expect(sent("/api/generated")).toMatchObject([
    { passes: ["susten", "grimsel", "furka"], end: null, in_parts: false },
  ]);
  const warning = text(screen.getByText("Your passes don't all fit.").closest(".warning")!);
  expect(warning).toContain("Together, they need 9 h 30 min of riding and 1 h of breaks.");
  const card = text(screen.getByRole("button", { name: /Details/ }));
  expect(card).toContain("Without Furka.");
  expect(card).toContain("Also on the way: Br\u00fcnig.");
  expect(document.body.textContent).toContain("Over Susten, Grimsel, Furka");

  answers["/api/generated"] = () => Response.json(NONE);
  await fireEvent.click(screen.getByRole("button", { name: "Show more" }));
  await screen.findByText(/found no more rides/);
  expect(sent("/api/generated")[1]).toMatchObject({ shown: [{ name: OVER.name }] });
  expect(screen.queryByRole("button", { name: "Show more" })).toBeNull();

  await openLoop();
  expect(document.querySelector(".ride")!.textContent).toMatch(/Without Furka.*Also on the way/s);
});

test("FR62: a removed pass gives the focus to the next one, and the old rides are gone", async () => {
  answers["/api/generated"] = () => Response.json({ ...NONE, loops: [OVER] });
  render(App);
  await kind("Passes");
  await chooseZurich();
  for (const name of ["Susten", "Grimsel", "Furka"]) await choosePass(name);
  await search();
  await screen.findByRole("heading", { name: "One ride fits your day" });
  expect(screen.queryByRole("button", { name: "Show more" })).toBeNull();
  await fireEvent.click(screen.getByRole("button", { name: "Change" }));
  expect(onMap.loops).toEqual([]);
  await fireEvent.click(screen.getByRole("button", { name: "Remove Grimsel" }));
  await tick();
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Remove Furka" }));
  await fireEvent.click(screen.getByRole("button", { name: "Remove Furka" }));
  await fireEvent.click(screen.getByRole("button", { name: "Remove Susten" }));
  await tick();
  expect(document.activeElement?.id).toBe("passes");
});

test("FR62: passes on the map can be tapped, and the start stays unless its field is used", async () => {
  render(App);
  expect(onMap.chosen).toBeNull();
  await kind("Passes");
  expect(onMap.chosen).toEqual([]);
  onMap.onpick([8.5, 47.3]); // There is no start yet.
  await tick();
  onMap.onchoose("susten");
  onMap.onpick([7, 46]);
  await tick();
  expect(chosenPasses()).toEqual(["Susten"]);
  expect((onMap as unknown as { start: { position: number[] } }).start.position).toEqual([
    8.5, 47.3,
  ]);
  await fireEvent.focusIn(screen.getByRole("combobox", { name: "Start" }));
  onMap.onpick([7, 46]);
  await tick();
  expect((onMap as unknown as { start: { position: number[] } }).start.position).toEqual([7, 46]);
  onMap.onchoose("susten");
  for (const { id } of PASSES.slice(0, 13)) {
    onMap.onchoose(id);
    await tick();
  }
  await tick();
  expect(chosenPasses()).toHaveLength(12);
  expect(screen.getByRole("alert").textContent).toMatch(/12 passes are the most/);
  const field = screen.getByRole("combobox", { name: "Passes, in any order" });
  await fireEvent.input(field, { target: { value: "Susten" } });
  expect(await screen.findByText("12 passes are the most. Remove one first.")).toBeTruthy();
});

test("FR62: the passes stay while the rider looks at another kind, and only count for theirs", async () => {
  render(App);
  await kind("Passes");
  await chooseZurich();
  await choosePass("Susten");
  await kind("Round trip");
  expect(onMap.chosen).toBeNull();
  await kind("Passes");
  expect(chosenPasses()).toEqual(["Susten"]);
  await kind("Round trip");
  await search();
  await screen.findByRole("heading", { name: /ride fits your day/ });
  expect(sent("/api/generated")[0]).not.toHaveProperty("passes");
});

test("FR62, FR52: the simple view names the passes, uses them, and can reset them", async () => {
  render(App);
  await kind("Passes");
  await chooseZurich();
  await choosePass("Susten");
  await fireEvent.click(screen.getByRole("button", { name: "Fewer options" }));
  expect(document.body.textContent).toContain("Also set: over Susten.");
  expect(screen.queryByRole("button", { name: "Surprise me" })).toBeNull();
  expect(onMap.chosen).toBeNull();
  await fireEvent.click(screen.getByRole("button", { name: "Reset" }));
  expect(document.body.textContent).not.toContain("Also set");
  await search();
  await screen.findByRole("heading", { name: /ride fits your day/ });
  expect(sent("/api/generated")[0]).not.toHaveProperty("passes");
});

test("FR62, FR21, FR22: chosen passes that can't be used are named with their status", async () => {
  const none = { source: null, date: null, expires: null };
  const closed = { ...none, name: "Furka", status: "closed", source: "https://www.ur.ch/" };
  const furka = { ...closed, date: "2026-12-26" };
  const susten = { ...none, name: "Susten", status: "unknown" };
  answers["/api/generated"] = (body) =>
    Response.json({
      ...NONE,
      avoids_unknown: true,
      passes_closed: [
        { ...furka, lon: 8.6, lat: 47.3 },
        { ...furka, name: "Nearpass", lon: 8.6, lat: 47.3 },
      ],
      not_usable: JSON.parse(body).include_closed ? [] : [furka, susten],
    });
  render(App);
  await kind("Passes");
  await chooseZurich();
  await choosePass("Susten");
  await choosePass("Furka");
  await search();
  await screen.findByText("Closed passes left out.");
  expect(screen.getByRole("link", { name: "Furka, source" }).getAttribute("href")).toBe(
    "https://www.ur.ch/",
  );
  expect(document.body.textContent).toContain("closed, as of 26 December 2026");
  // One box for both
  expect(screen.queryByText("Unknown passes left out.")).toBeNull();
  const box = screen.getByText("Closed passes left out.").closest(".warning")!;
  expect(text(box)).toContain("Susten: unknown if open. There can be snow and ice.");
  expect(screen.getAllByRole("button", { name: INCLUDE })).toHaveLength(1);
  await fireEvent.click(screen.getByRole("button", { name: "Include closed ones too" }));
  await vi.waitFor(() => expect(sent("/api/generated")).toHaveLength(2));
  expect(sent("/api/generated")[1]).toMatchObject({
    include_closed: true,
    passes: ["susten", "furka"],
  });
  await vi.waitFor(() => expect(screen.queryByText("Closed passes left out.")).toBeNull());
});

test("FR62, FR30: a ride over chosen passes is saved like any other", async () => {
  answers["/api/generated"] = () => Response.json({ ...NONE, loops: [OVER] });
  render(App);
  await kind("Passes");
  await chooseZurich();
  await choosePass("Susten");
  await search();
  await openLoop();
  await fireEvent.click(await screen.findByRole("button", { name: "Save on this device" }));
  expect(loadRides()[0]!.plan!.ride).not.toHaveProperty("passes");
});

test("FR62, FR56, FR61: on another day, what the search left out isn't said about that day", async () => {
  vi.useFakeTimers({ toFake: ["Date"], now: NOON });
  const ban = {
    when: "on Saturdays",
    source: "https://x.ch/",
    date: "2027-01-01",
    arrival: null,
    next_day: DAYS[1],
  };
  const susten = {
    name: "Susten",
    status: "unknown",
    source: null,
    date: null,
    expires: null,
    ban,
  };
  const days = DAYS.map((date) => ({ ...noOutlook(date), rank: [0] }));
  const [ricken] = MADE.passes;
  const grimsel = { ...ricken!, name: "Grimsel" };
  const over = { ...OVER, passes: [grimsel, ricken], missing: ["Susten"], also: ["Ricken"] };
  const answer = { ...NONE, loops: [over], not_usable: [susten], avoids_unknown: true };
  answers["/api/generated"] = () => Response.json({ ...answer, best_days: days });
  const passes = [ricken]; // It goes around the other one on this day.
  answers["/api/day"] = () => Response.json({ ...NONE, loops: [{ ...OVER, id: "0", passes }] });
  render(App);
  await fireEvent.input(screen.getByLabelText("Date"), { target: { value: DAYS[0] } });
  await fireEvent.input(screen.getByLabelText("Leave at"), { target: { value: "13:00" } });
  await fireEvent.input(screen.getByLabelText("Back by"), { target: { value: "20:00" } });
  await kind("Passes");
  await chooseZurich();
  await choosePass("Susten");
  await choosePass("Grimsel");
  await search();
  await screen.findByText("Closed passes left out.");
  // The pass is only banned, so the button for others with an unknown status is still there.
  expect(screen.getByRole("button", { name: INCLUDE })).toBeTruthy();
  await fireEvent.click(bar().getAllByRole("button")[1]!);
  const box = (await screen.findByText("Some of your passes left out.")).closest(".warning")!;
  expect(text(box)).toMatch(/found for Sat 3 Jul, without Susten/);
  expect(screen.queryByText("Closed passes left out.")).toBeNull();
  // From the ride as it is on this day
  expect(text(screen.getByRole("button", { name: /Details/ }))).toMatch(
    /Without Susten, Grimsel\. Also on the way: Ricken\./,
  );
  await fireEvent.click(screen.getByRole("button", { name: "Search again for Sun 4 Jul" }));
  await vi.waitFor(() => expect(sent("/api/generated")).toHaveLength(2));
  expect(sent("/api/generated")[1]).toMatchObject({
    date: DAYS[1],
    passes: ["susten", "grimsel"],
  });
});

test.each([
  ["without Susten", { unreachable: ["Susten"] }],
  ["when your passes didn't all fit", { needed: { riding_seconds: 3600, break_seconds: 0 } }],
  ["", {}],
])("FR62, FR56: on another day, only a new search can add rides: %s", async (reason, more) => {
  vi.useFakeTimers({ toFake: ["Date"], now: NOON });
  const best_days = DAYS.map((date) => ({ ...noOutlook(date), rank: [0] }));
  answers["/api/generated"] = () =>
    Response.json({ ...NONE, loops: [OVER], has_others: true, best_days, ...more });
  answers["/api/day"] = () => Response.json({ ...NONE, loops: [{ ...OVER, id: "0" }] });
  render(App);
  await fireEvent.input(screen.getByLabelText("Date"), { target: { value: DAYS[0] } });
  await kind("Passes");
  await chooseZurich();
  await choosePass("Susten");
  await search();
  expect(await screen.findByRole("button", { name: "Show more" })).toBeTruthy();
  await fireEvent.click(bar().getAllByRole("button")[1]!);
  const again = await screen.findByRole("button", { name: "Search again for Sun 4 Jul" });
  expect(screen.queryByRole("button", { name: "Show more" })).toBeNull();
  expect(screen.queryByText("No way to your passes.")).toBeNull();
  expect(screen.queryByText("Your passes don't all fit.")).toBeNull();
  const box = again.closest(".warning");
  if (reason) expect(text(box!)).toContain(`found for Sat 3 Jul, ${reason}. On Sun 4 Jul`);
  else expect(box).toBeNull();
  await fireEvent.click(again);
  await vi.waitFor(() => expect(sent("/api/generated")).toHaveLength(2));
  expect(sent("/api/generated")[1]).toMatchObject({ date: DAYS[1], shown: [] });
});

test("FR62: chosen passes that no road reaches are named", async () => {
  const needed = { riding_seconds: 3600, break_seconds: 0 };
  answers["/api/generated"] = () => Response.json({ ...NONE, unreachable: ["Susten"], needed });
  render(App);
  await kind("Passes");
  await chooseZurich();
  await choosePass("Susten");
  await search();
  await screen.findByText("No way to your passes.");
  expect(document.body.textContent).toContain("no open road from your start to Susten.");
  expect(text(document.body)).toContain("The others together need 1 h of riding.");
});

test("FR62: after an own ride, a tap beside a pass still doesn't move the start", async () => {
  answers["/api/generated"] = () => Response.json({ ...NONE, loops: [OVER] });
  render(App);
  await kind("Passes");
  await chooseZurich();
  await choosePass("Susten");
  onMap.onchoose("grimsel");
  await tick();
  expect(screen.queryByText(/Susten added/)).toBeNull(); // It would be about an older choice.
  await search();
  await openLoop();
  await fireEvent.click(await screen.findByRole("button", { name: "Edit waypoints" }));
  await fireEvent.click(await screen.findByRole("button", { name: "Change times" }));
  await fireEvent.click(screen.getByRole("button", { name: "Find rides instead" }));
  onMap.onpick([7, 46]);
  await tick();
  const { start } = onMap as unknown as { start: { position: number[] } };
  expect(start.position).toEqual([8.54, 47.38]);
});
