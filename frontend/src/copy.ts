import {
  ApiError,
  type Closure,
  type Disruption,
  type Forecast,
  type Ban,
  type FuelRange,
  type Limits,
  type Loop,
  type Part,
  type PassStatus,
  type Place,
  type Position,
  type Ride,
  type Roads,
  type Start,
  type Suggestions,
  type Waypoint,
} from "./api";
import { isRideLink } from "./link";
import type { Own } from "./own";
import type { Bike, Preferences, Saved } from "./saved";

/** What "Save a copy" writes. Older copies have fewer parts. */
export interface Copy {
  rides: Saved[];
  preferences: Preferences;
  view?: "simple" | "full";
  panel?: number | null;
  passes?: string[];
  start?: Start | null;
}

const MAX_FILE = 10_000_000; // Bytes. Browsers keep about 5 million characters.

type Check = (value: unknown) => boolean;

const text: Check = (value) => typeof value === "string";
const flag: Check = (value) => typeof value === "boolean";
const number: Check = (value) => Number.isFinite(value);
const instant: Check = (value) => text(value) && !Number.isNaN(Date.parse(value as string));
const matches =
  (pattern: RegExp): Check =>
  (value) =>
    text(value) && pattern.test(value as string);
const within =
  (least: number, most: number): Check =>
  (value) =>
    number(value) && (value as number) >= least && (value as number) <= most;
const oneOf =
  (...values: unknown[]): Check =>
  (value) =>
    values.includes(value);
const orNull =
  (check: Check): Check =>
  (value) =>
    value === null || check(value);
/** Missing in copies of an older version. */
const maybe =
  (check: Check): Check =>
  (value) =>
    value === undefined || check(value);
const list =
  (check: Check, least = 0, most = Infinity): Check =>
  (value) =>
    Array.isArray(value) && value.length >= least && value.length <= most && value.every(check);
/** The app can't show two of the same. */
const distinct =
  (check: Check, name: (one: never) => unknown): Check =>
  (value) =>
    list(check)(value) &&
    new Set((value as never[]).map(name)).size === (value as unknown[]).length;
/** The type makes sure that no part is forgotten. */
const shape =
  <Whole>(parts: { [Key in keyof Required<Whole>]: Check }): Check =>
  (value) =>
    typeof value === "object" &&
    value !== null &&
    Object.entries<Check>(parts).every(([key, check]) =>
      check((value as Record<string, unknown>)[key]),
    );

const lon = within(-180, 180);
const lat = within(-90, 90);
const position: Check = (value) =>
  list(number, 2, 2)(value) && lon((value as Position)[0]) && lat((value as Position)[1]);
const time = matches(/^([01]\d|2[0-3]):[0-5]\d$/);
const start = { name: text, position };
export const isStart = shape<Start>(start);

const closure = { metres: number, updated: instant, is_part_time: flag };
const part = shape<Part>({
  from_metres: number,
  to_metres: number,
  earliest: instant,
  latest: instant,
  rain: orNull(number),
  least_rain: maybe(orNull(number)),
  rain_probability: orNull(number),
  temperature: orNull(number),
  warmest: maybe(orNull(number)),
  gusts: orNull(number),
  wind: maybe(orNull(number)),
  wind_from: maybe(orNull(number)),
  sun: maybe(oneOf("sunny", "mixed", "cloudy", "part_shadow", "shadow", "dark", null)),
  thunderstorm: orNull(flag),
  ice: flag,
  strong_gusts: flag,
  is_complete: flag,
});
const forecast = shape<Forecast>({
  departure: instant,
  back: instant,
  outlook: oneOf("dry", "within", "unknown", "over"),
  over: list(oneOf("rain", "cold", "gusts")),
  is_old: flag,
  has_gaps: flag,
  is_beyond: flag,
  fetched: orNull(instant),
  checked: maybe(orNull(instant)),
  top_height: orNull(number),
  top_temperature: orNull(number),
  parts: list(part, 1),
  wet: orNull(
    shape<NonNullable<Forecast["wet"]>>({ metres: orNull(number), earliest: orNull(instant) }),
  ),
  sunset: orNull(instant),
  sunrise: orNull(instant),
  is_sunny: maybe(flag),
  shadow_from: maybe(orNull(instant)),
  rank: list(number),
});
const ban = maybe(
  orNull(
    shape<Ban>({
      when: text,
      source: text,
      date: instant,
      arrival: orNull(instant),
      next_day: orNull(matches(/^\d{4}-\d\d-\d\d$/)),
    }),
  ),
);
const passes = distinct(
  shape<PassStatus>({
    name: text,
    status: oneOf("open", "closed", "unknown"),
    source: orNull(text),
    date: orNull(instant),
    expires: orNull(instant),
    lon: maybe(lon),
    lat: maybe(lat),
    ban,
  }),
  ({ name }: PassStatus) => name,
);
const marked = shape<PassStatus>({
  name: text,
  status: oneOf("open", "closed", "unknown"),
  source: orNull(text),
  date: orNull(instant),
  expires: orNull(instant),
  lon,
  lat,
  ban,
});
/** The map needs the place for its signs, and why each is closed. */
const shut = distinct(
  (value) =>
    marked(value) &&
    !!((value as PassStatus).status === "closed"
      ? (value as PassStatus).date
      : (value as PassStatus).ban),
  ({ name }: PassStatus) => name,
);
const anything: Check = () => true;
const loop = shape<Loop>({
  id: text,
  name: text,
  description: text,
  draft: flag,
  metres: number,
  riding_seconds: number,
  break_seconds: number,
  dead_end_metres: maybe(number),
  passes,
  avoided: maybe(passes),
  missing: maybe(list(text)),
  also: maybe(list(text)),
  unknown_heights: list(shape<Loop["unknown_heights"][number]>({ metres: number, height: number })),
  possible_closures: list(shape<Closure>(closure)),
  disruptions: list(shape<Disruption>({ ...closure, kind: oneOf("works", "jam", "hazard") })),
  closed_road: orNull(shape<Closure>(closure)),
  closed_on_plan: anything,
  waypoints: list(shape<Loop["waypoints"][number]>({ name: text, lon, lat })),
  forecast,
  places: list(
    shape<Place>({
      kind: oneOf("fuel", "rest_area", "services", "picnic_site"),
      name: text,
      lon,
      lat,
      metres: number,
      opening_hours: orNull(text),
      is_open: orNull(flag),
    }),
  ),
  fuel: orNull(
    shape<NonNullable<Loop["fuel"]>>({
      stops: list(number),
      gaps: list(
        shape<NonNullable<Loop["fuel"]>["gaps"][number]>({
          from_metres: number,
          to_metres: number,
        }),
      ),
    }),
  ),
  line: list(position, 2),
  heights: maybe(
    list(shape<NonNullable<Loop["heights"]>[number]>({ distance: number, height: number })),
  ),
  isGenerated: maybe(flag),
  isNew: maybe(flag),
});
const roads = shape<Roads>({
  curviness: oneOf("direct", "some", "most"),
  motorways: flag,
  tolls: flag,
  unpaved: flag,
});
const limits = shape<Limits>({
  rain: within(0, 1000),
  coldest: orNull(number),
  gusts: orNull(number),
  is_riding_first: flag,
});
const plan = shape<NonNullable<Saved["plan"]>>({
  own: shape<Own>({
    name: text,
    publicName: text,
    waypoints: list(shape<Waypoint>({ ...start, isPublic: flag })),
    end: orNull(shape<Start>(start)),
    privatePlaces: list(position),
    notes: distinct(text, (note) => note),
  }),
  ride: shape<Ride>({
    start: shape<Start>(start),
    end: orNull(shape<Start>(start)),
    date: matches(/^\d{4}-\d\d-\d\d$/),
    leave: time,
    back: time,
    maxRidingMinutes: number,
    breakMinutes: orNull(number),
    roads,
    limits,
    fuel: orNull(shape<FuelRange>({ full_km: number, remaining_km: number, reserve: number })),
    includeUnknown: maybe(flag),
    includeClosed: maybe(flag),
    passes: anything, // Only for a search
  }),
});
const saved = shape<Saved>({
  id: text,
  name: text,
  isFavourite: flag,
  loaded: instant,
  // A saved ride needs only these. The others are about a whole list.
  found: shape<Suggestions>({
    loops: list(loop, 1, 1),
    shortest: anything,
    closed: anything,
    unknown: anything,
    avoids_unknown: anything,
    not_usable: anything,
    needed: anything,
    has_others: anything,
    unreachable: anything,
    searched: anything,
    available: number,
    closures_checked: orNull(instant),
    best_days: anything,
    passes_closed: maybe(shut),
    closures_old: maybe(flag),
    is_partial: anything,
    has_more: maybe(flag),
    detour: anything,
    skipped: anything,
  }),
  plan: orNull(plan),
  hash: orNull((value) => text(value) && isRideLink(value as string)),
});
const copy = shape<Copy>({
  rides: list(saved),
  preferences: shape<Preferences>({
    riding: within(1, 1440),
    breaks: matches(/^(auto|\d{1,4})$/),
    roads,
    limits,
    bike: shape<Bike>({
      full: orNull(within(1, 10_000)),
      left: orNull(within(0, 10_000)),
      reserve: within(0, 100),
    }),
  }),
  view: maybe(oneOf("simple", "full")),
  panel: maybe(orNull(within(1, 10_000))),
  passes: maybe(list(matches(/^[a-z0-9-]{1,60}$/), 0, 1000)),
  start: maybe(orNull(isStart)),
});

/** Checks all of it, because a damaged ride would stay on the device (FR29, QR14). */
export async function readCopy(file: File): Promise<Copy> {
  if (file.size > MAX_FILE) throw new ApiError("This file is too large. The limit is 10 MB.");
  let read: unknown;
  try {
    read = JSON.parse(await file.text());
  } catch {
    throw new ApiError("This isn't a copy from Dryline, or it is damaged.");
  }
  if (!copy(read) || (read as Copy).rides.some((one) => !one.plan === !one.hash)) {
    throw new ApiError("This isn't a copy from Dryline, or it is damaged.");
  }
  const { rides, ...others } = read as Copy;
  const nothing = { shortest: null, closed: [], unknown: [], avoids_unknown: false };
  return {
    ...others,
    rides: rides.map((one) => ({
      ...one,
      found: { ...one.found, ...nothing, best_days: null, is_partial: false },
    })),
  };
}
