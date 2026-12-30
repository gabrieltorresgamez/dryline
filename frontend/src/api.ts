export type Position = [lon: number, lat: number];

export interface Start {
  name: string;
  position: Position;
}

/** The name of a start that the device found. */
export const HERE = "Your location";

export interface Waypoint extends Start {
  /** An unchanged stop of a published loop. All others can show where the rider lives. */
  isPublic: boolean;
}

/** Which roads the rider likes. */
export interface Roads {
  curviness: "direct" | "some" | "most";
  motorways: boolean;
  tolls: boolean;
  unpaved: boolean;
}

/** What weather the rider accepts. null: any. */
export interface Limits {
  rain: number;
  coldest: number | null;
  gusts: number | null;
  is_riding_first: boolean;
}

// The same as on the server.
export const DEFAULT_ROADS: Roads = {
  curviness: "most",
  motorways: false,
  tolls: true,
  unpaved: false,
};
export const DEFAULT_LIMITS: Limits = {
  rain: 0,
  coldest: null,
  gusts: null,
  is_riding_first: false,
};

/** How far the bike can go. The reserve is a share of the full range. */
export interface FuelRange {
  full_km: number;
  remaining_km: number;
  reserve: number;
}

export interface Ride {
  start: Start;
  /** null: back to the start. */
  end: Start | null;
  date: string;
  leave: string;
  back: string;
  maxRidingMinutes: number;
  /** null lets the app choose. */
  breakMinutes: number | null;
  roads: Roads;
  limits: Limits;
  /** null: the rider didn't enter it. */
  fuel: FuelRange | null;
  /** Also loops over passes without a current status. */
  includeUnknown?: boolean;
  /** Also rides over closed and unknown passes, to plan ahead (FR21). */
  includeClosed?: boolean;
  /** The ids of those that a round trip should have, in any order (FR62). Missing: any passes. */
  passes?: string[];
}

/** The worst known values of one part of the ride. null is missing, never zero. */
export interface Part {
  from_metres: number;
  to_metres: number;
  earliest: string;
  latest: string;
  rain: number | null;
  /** Null: not fully known. Missing in rides that were saved before it existed. */
  least_rain?: number | null;
  rain_probability: number | null;
  /** The lowest. */
  temperature: number | null;
  /** Null: not fully known. Missing in rides that were saved before it existed. */
  warmest?: number | null;
  gusts: number | null;
  /** The strongest mean wind in km/h. Null: not fully known. Missing in older saved rides. */
  wind?: number | null;
  /** Where it blows from, in degrees clockwise from north. */
  wind_from?: number | null;
  /** Null: not known. Mountain shadows only, without trees and buildings. */
  sun?: "sunny" | "mixed" | "cloudy" | "part_shadow" | "shadow" | "dark" | null;
  thunderstorm: boolean | null;
  ice: boolean;
  strong_gusts: boolean;
  is_complete: boolean;
}

export interface Forecast {
  departure: string;
  back: string;
  /** Within: some rain, but not more than the rider accepts. */
  outlook: "dry" | "within" | "unknown" | "over";
  /** Which limits of the rider. */
  over: ("rain" | "cold" | "gusts")[];
  is_old: boolean;
  has_gaps: boolean;
  /** At least the end of the ride is too far ahead for a forecast. */
  is_beyond: boolean;
  fetched: string | null;
  /** When it was last known to be the newest. Missing in rides that were saved before it existed. */
  checked?: string | null;
  top_height: number | null;
  top_temperature: number | null;
  parts: Part[];
  /** Where the road may first be wet from earlier rain or snow. metres null: that isn't known. */
  wet: { metres: number | null; earliest: string | null } | null;
  /** Only if part of the ride is after it. */
  sunset: string | null;
  /** Only if part of the ride is before it. */
  sunrise: string | null;
  /** Mostly. False also if that isn't known. Both are missing in older saved rides. */
  is_sunny?: boolean;
  /** From when on a sunny ride stays in the shadow of mountains. */
  shadow_from?: string | null;
  /** To sort loops from several answers. Lower is better, and the first difference decides. */
  rank: number[];
}

/** A fuel station or a place to rest, close to the way. */
export interface Place {
  kind: "fuel" | "rest_area" | "services" | "picnic_site";
  name: string;
  lon: number;
  lat: number;
  /** From the start of the ride. */
  metres: number;
  /** As written in OpenStreetMap. */
  opening_hours: string | null;
  /** When the ride gets there. null: unknown. */
  is_open: boolean | null;
}

export interface Loop {
  id: string;
  name: string;
  description: string;
  draft: boolean;
  metres: number;
  riding_seconds: number;
  break_seconds: number;
  /** Of a generated loop: into places and back out on the same road, one way. Missing in older saved rides. */
  dead_end_metres?: number;
  passes: PassStatus[];
  /** The names of chosen passes that it doesn't have, and of others on the way (FR62). */
  missing?: string[];
  also?: string[];
  /** With a ban, so the ride goes around them (FR61). Older saved rides don't have it. */
  avoided?: PassStatus[];
  /** High roads that aren't one of the known passes, so nobody knows if they are open. */
  unknown_heights: { metres: number; height: number }[];
  /** Only nearby, at one place, or at certain hours, so they may not affect the ride. */
  possible_closures: Closure[];
  /** Roadworks and the like on the ride, in riding order. The road is open. */
  disruptions: Disruption[];
  /** Only on the rider's own rides, and on those planned ahead. */
  closed_road: Closure | null;
  /** The first closed place on the way as it was planned, if the app sent that (FR20). */
  closed_on_plan?: { name: string | null; metres: number; ban?: Ban | null } | null;
  /** Without the start and the end. */
  waypoints: { name: string; lon: number; lat: number }[];
  forecast: Forecast;
  places: Place[];
  /** Which places to fill up at, and where no station is in reach. null: the range is unknown. */
  fuel: { stops: number[]; gaps: { from_metres: number; to_metres: number }[] } | null;
  line: Position[];
  /** Only for rides from this device. */
  heights?: { distance: number; height: number }[];
  /** Made for this ride, not picked by hand. Its stops can show where the rider lives. */
  isGenerated?: boolean;
  /** Added to a list that the rider had already seen. */
  isNew?: boolean;
}

export interface Disruption extends Closure {
  kind: "works" | "jam" | "hazard";
}

export interface Closure {
  /** From the start of the ride. */
  metres: number;
  updated: string;
  is_part_time: boolean;
}

/**
 * No motorcycles at certain times, and the ride or the search is about such a time (FR61). The pass
 * can be closed for everyone too, which its status says.
 */
export interface Ban {
  /** Such as "on Sundays and public holidays, 09:00 to 16:00". */
  when: string;
  source: string;
  /** When somebody read it there. */
  date: string;
  /** Of the ride. null: the pass is avoided. */
  arrival: string | null;
  /** The first one after it without the ban. */
  next_day: string | null;
}

export interface PassStatus {
  name: string;
  status: "open" | "closed" | "unknown";
  /** A link, or the name of the traffic feed. */
  source: string | null;
  date: string | null;
  /** Until when it counts as open. */
  expires: string | null;
  /** Rides saved by an older version don't have it. */
  lon?: number;
  lat?: number;
  ban?: Ban | null;
}

export interface Suggestions {
  loops: Loop[];
  /** The shortest loop that takes too long, if none fits. */
  shortest: { name: string; riding_seconds: number; break_seconds: number } | null;
  /** Left out, with the closed passes, and when a closed road on it was reported. */
  closed: { name: string; passes: PassStatus[]; road_updated: string | null }[];
  /** Left out, because the status of these passes is unknown. */
  unknown: { name: string; passes: string[] }[];
  /** There could be other loops, over passes without a current status. */
  avoids_unknown: boolean;
  /** Chosen passes that the search left out because of their status (FR62). */
  not_usable?: PassStatus[];
  /** What a ride over all others needs, if that doesn't fit. */
  needed?: { riding_seconds: number; break_seconds: number } | null;
  /** The names of chosen passes without a way from the start. */
  unreachable?: string[];
  /** Set by the page itself: the day of the search, if the rides are shown for another one. */
  searched?: string;
  /** Another search can find more ways over the chosen passes. */
  has_others?: boolean;
  /** How many loops exist at all. */
  available: number;
  /** Everywhere, for the map. Missing in rides that were saved before it existed. */
  passes_closed?: PassStatus[];
  /** When the traffic feed last answered. null: never, or it is off. */
  closures_checked: string | null;
  /** The best of these loops on each day that was asked for. null: not known (FR56). */
  best_days?: DayOutlook[] | null;
  /** Set by the page itself, which can stay open for hours. */
  closures_old?: boolean;
  /** The server is still looking for other loops. */
  has_more?: boolean;
  /** Set by the page itself, if the server had a problem with the loops picked by hand. */
  is_partial?: boolean;
  /** Set by the page itself: what is closed on the planned way, if there is a way around (FR20). */
  detour?: string;
  /** Set by the page itself: how many stops count as reached only because of the time (FR20). */
  skipped?: number;
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status = 0,
  ) {
    super(message);
  }
}

const UNREACHABLE = "Dryline can't be reached. Check your connection and try again.";

async function ask(path: string, body: object, signal?: AbortSignal): Promise<Response> {
  let answer: Response;
  try {
    answer = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal,
    });
  } catch {
    throw new ApiError(UNREACHABLE);
  }
  if (answer.ok) return answer;
  const detail = await answer
    .json()
    .then((body) => body.detail)
    .catch(() => null);
  // Only our own messages are text. Anything else is a list of field errors.
  throw new ApiError(
    typeof detail === "string" ? detail : "Something went wrong. Check your entries and try again.",
    answer.status,
  );
}

const post = async <Answer>(path: string, body: object, signal?: AbortSignal): Promise<Answer> =>
  (await ask(path, body, signal)).json();

/** One or more answers, each on its own line, as soon as they arrive. */
async function* postForParts<Answer>(
  path: string,
  body: object,
  signal: AbortSignal,
): AsyncGenerator<Answer> {
  const reader = (await ask(path, body, signal))
    .body!.pipeThrough(new TextDecoderStream())
    .getReader();
  let text = "";
  for (;;) {
    const { done, value } = await reader.read().catch(() => {
      throw new ApiError(UNREACHABLE);
    });
    const lines = (text += value ?? "").split("\n");
    text = done ? "" : lines.pop()!;
    for (const line of lines) if (line) yield JSON.parse(line);
    if (done) return;
  }
}

/** What went wrong, in words for the rider. */
export const message = (error: unknown) =>
  error instanceof ApiError ? error.message : "Something went wrong. Try again.";

const place = ([lon, lat]: Position) => ({ lon, lat });

const details = (ride: Ride) => ({
  start: place(ride.start.position),
  end: ride.end && place(ride.end.position),
  date: ride.date,
  leave: ride.leave,
  back: ride.back,
  max_riding_minutes: ride.maxRidingMinutes,
  break_minutes: ride.breakMinutes,
  include_unknown: ride.includeUnknown ?? false,
  include_closed: ride.includeClosed ?? false,
  roads: ride.roads,
  limits: ride.limits,
  fuel: ride.fuel,
});

const NOTHING: Suggestions = {
  loops: [],
  shortest: null,
  closed: [],
  unknown: [],
  avoids_unknown: false,
  available: 0,
  closures_checked: null,
  best_days: [],
};

/** Loops picked by hand. If only they have a problem, Dryline can still make others. */
export async function findLoops(ride: Ride, days: string[] = []): Promise<Suggestions> {
  // None of them goes to another place, or over passes that the rider chooses.
  if (ride.end || ride.passes) return NOTHING;
  try {
    return await post<Suggestions>("/api/suggestions", { ...details(ride), days });
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 500) throw error;
    return { ...NOTHING, is_partial: true };
  }
}

/** The nearest city, town, or village to each place. Empty if none is known. */
export async function townsNear(places: Position[]): Promise<string[]> {
  const points = places.map(([lon, lat]) => ({ lon, lat }));
  return (await post<{ names: string[] }>("/api/near", { points })).names;
}

/** The server takes no longer lists. */
export const MOST_SHOWN = 40;

/**
 * Loops made for this ride, other ones than those shown already. Takes some seconds. In parts, the
 * first ones can arrive before the others.
 */
export async function* makeLoops(
  ride: Ride,
  shown: Loop[],
  signal: AbortSignal,
  days: string[] = [],
  inParts = false,
): AsyncGenerator<Suggestions> {
  const others = shown.map(({ name, waypoints, isGenerated }) => ({
    name,
    is_picked: !isGenerated,
    stops: waypoints.map(({ lon, lat }) => ({ lon: +lon.toFixed(6), lat: +lat.toFixed(6) })),
  }));
  let isComplete = false;
  for await (const found of postForParts<Suggestions>(
    "/api/generated",
    {
      ...details(ride),
      ...(ride.passes && { passes: ride.passes }),
      shown: others,
      days,
      in_parts: inParts,
    },
    signal,
  )) {
    isComplete = !found.has_more;
    yield { ...found, loops: found.loops.map((loop) => ({ ...loop, isGenerated: true })) };
  }
  if (!isComplete) throw new Error("The other rides are missing.");
}

/** Nobody can ride it now (FR21), or not at that time (FR61). */
export const isClosed = (loop: Loop) =>
  !!loop.closed_road || loop.passes.some(({ status, ban }) => status === "closed" || ban);

/** Both in one list, the best weather first (FR14). Further ones come after those already shown. */
export function together(
  picked: Suggestions,
  made: Suggestions,
  ride: Ride,
  isFurther = false,
): Suggestions {
  if (!picked.loops.length && (ride.end || ride.passes)) return made;
  const ranked = (loops: Loop[]) =>
    loops.toSorted((a, b) => {
      if (isClosed(a) !== isClosed(b)) return isClosed(a) ? 1 : -1;
      const i = a.forecast.rank.findIndex((value, i) => value !== b.forecast.rank[i]);
      return i < 0 ? 0 : a.forecast.rank[i]! - b.forecast.rank[i]!;
    });
  const checked = [made.closures_checked];
  if (!picked.is_partial) checked.push(picked.closures_checked);
  return {
    ...picked,
    loops: isFurther
      ? [...picked.loops, ...ranked(made.loops)]
      : ranked([...picked.loops, ...made.loops]),
    avoids_unknown: made.avoids_unknown,
    available: picked.available + made.available,
    has_others: made.has_others,
    passes_closed: made.passes_closed,
    closures_checked: checked.includes(null) ? null : checked.sort()[0]!,
  };
}

/** One ride over these stops. Without a time to be back, it leaves exactly at the given time. */
export async function rideOver(
  stops: Position[],
  ride: {
    date: string;
    leave: string;
    back?: string;
    breakMinutes: number | null;
    roads: Roads;
    limits?: Limits;
    fuel?: FuelRange | null;
    includeClosed?: boolean;
    /** The rest of the way as it was planned, to hear what is closed on it (FR20). */
    planned?: Position[];
  },
  name: string,
): Promise<Suggestions> {
  const found = await post<Suggestions>("/api/rides", {
    stops: stops.map(place),
    date: ride.date,
    leave: ride.leave,
    back: ride.back ?? null,
    break_minutes: ride.breakMinutes,
    roads: ride.roads,
    limits: ride.limits ?? DEFAULT_LIMITS,
    fuel: ride.fuel ?? null,
    include_closed: ride.includeClosed ?? false,
    planned: ride.planned ?? [],
  });
  // The name stays in the browser, because it can come from a private file.
  return { ...found, loops: found.loops.map((loop) => ({ ...loop, name })) };
}

/** What the rider has to know about the best ride before choosing this day. */
export interface DayOutlook {
  date: string;
  outlook: Forecast["outlook"];
  over: Forecast["over"];
  is_sunny: boolean;
  departure: string;
  /** When the forecast was last known to be the newest. */
  checked: string | null;
  is_closed: boolean;
  warnings: ("ice" | "storm" | "gusts" | "wet" | "dark" | "unknown" | "closure")[];
  /** To compare it with another answer, like a forecast. */
  rank: number[];
}

const several = (rides: Position[][], ride: Ride) => ({
  rides: rides.map((stops) => stops.map(place)),
  leave: ride.leave,
  back: ride.back,
  break_minutes: ride.breakMinutes,
  roads: ride.roads,
  limits: ride.limits,
  include_closed: ride.includeClosed ?? false,
});

/** The best of these rides on each day. Days that have too little time left are left out. */
export const daysOf = (rides: Position[][], ride: Ride, days: string[]): Promise<DayOutlook[]> =>
  post("/api/days", { ...several(rides, ride), days });

/** The server compares no more rides. */
const MOST_COMPARED = 50;

const stopsOf = (loops: Loop[], { start, end }: Ride): Position[][] =>
  loops
    .slice(0, MOST_COMPARED)
    .map(({ waypoints }) => [
      start.position,
      ...waypoints.map(({ lon, lat }): Position => [+lon.toFixed(6), +lat.toFixed(6)]),
      (end ?? start).position,
    ]);

/** With the rules of a search, because a detour or an old status can leave out a loop (FR56). */
const ofSearch = (loops: Loop[], ride: Ride) => ({
  ...several(stopsOf(loops, ride), ride),
  max_riding_minutes: ride.maxRidingMinutes,
  include_unknown: ride.includeUnknown ?? false,
});

/** The best of these loops on each day. Days that none of them fits are left out. */
export const loopDays = (loops: Loop[], ride: Ride, days: string[]): Promise<DayOutlook[]> =>
  post("/api/days", { ...ofSearch(loops, ride), days });

/** A closure or a ban can lead it around a chosen pass on another day (FR62). */
function overPasses(before: Loop, now: Loop): Pick<Loop, "missing" | "also"> {
  const { missing = [], also = [] } = before;
  const others = (loop: Loop, names: string[]) =>
    loop.passes.map(({ name }) => name).filter((name) => !names.includes(name));
  const chosen = [...missing, ...others(before, also)];
  const its = others(now, []);
  return { missing: chosen.filter((name) => !its.includes(name)), also: others(now, chosen) };
}

/** The same loops on another day, the best first. Without those that don't fit it. */
export async function loopsOn(loops: Loop[], ride: Ride): Promise<Suggestions> {
  const { date, fuel } = ride;
  const body = { ...ofSearch(loops, ride), date, fuel };
  const found = await post<Suggestions>("/api/day", body);
  const same = found.loops.map((loop) => {
    const before = loops[Number(loop.id)]!;
    const { id, name, description, draft, dead_end_metres, waypoints, isGenerated } = before;
    return {
      ...loop,
      ...{ id, name, description, draft, dead_end_metres, waypoints, isGenerated },
      ...(ride.passes && overPasses(before, loop)),
    };
  });
  return { ...found, loops: same };
}

export function followTrack(
  points: Position[],
  roads: Roads,
): Promise<{ stops: Position[]; missed_metres: number }> {
  return post("/api/tracks", { points, roads });
}

export interface MeetingPoint {
  name: string;
  lon: number;
  lat: number;
  metres_from_start: number;
  /** Less than 2 km from the start, so it hints at where the rider lives. */
  is_close: boolean;
}

/** The whole ride with the rider's own start, only for the server. */
export interface Private {
  stops: Waypoint[];
  privatePlaces: Position[];
  ride: Ride;
}

const privately = ({ stops, privatePlaces, ride }: Private) => ({
  stops: stops.map((stop) => ({ ...place(stop.position), is_public: stop.isPublic })),
  private: privatePlaces.map(place),
  date: ride.date,
  leave: ride.leave,
  back: ride.back,
  roads: ride.roads,
  include_closed: ride.includeClosed ?? false,
});

export async function meetingPoints(whole: Private): Promise<MeetingPoint[]> {
  const answer = await post<{ proposed: MeetingPoint[] }>("/api/shared-stops", privately(whole));
  return answer.proposed;
}

/** What others see of the ride, which never includes its start. */
export function stopsForOthers(
  whole: Private,
  meeting: Position,
  end: Position | null,
): Promise<{ stops: Position[]; seconds_to_meeting: number }> {
  return post("/api/shared-stops", {
    ...privately(whole),
    meeting: place(meeting),
    end: end && place(end),
  });
}

/** Rain for the map. */
export interface RainPicture {
  /** With its content, as a data URL. */
  image: string;
  /** From the top left, clockwise. */
  corners: [Position, Position, Position, Position];
}

/** Where it rains now. */
export interface RadarImage extends RainPicture {
  measured: string;
  is_old: boolean;
  /** The least rain of each colour, in mm/h. */
  steps: { from: number; colour: string }[];
}

export async function radarNow(): Promise<RadarImage> {
  const answer = await fetch("/api/radar");
  if (!answer.ok) throw new ApiError("The rain radar isn't available.", answer.status);
  return answer.json();
}

export interface RainForecast extends Pick<RadarImage, "corners" | "steps"> {
  /** Every hour that was asked for. */
  hours: {
    start: string;
    state: "new" | "old" | "unknown";
    /** When the forecast began, and when that was last known to be the newest. Null: unknown */
    run: string | null;
    checked: string | null;
    /** Hatched if the rain is unknown */
    image: string;
  }[];
}

/** All hours between two times, in ms, so that the server doesn't learn where the rider looks. */
export async function rainForecast(from: number, to: number): Promise<RainForecast> {
  const time = (at: number) => new Date(at).toISOString();
  const answer = await fetch(`/api/rain-forecast?from=${time(from)}&to=${time(to)}`);
  if (!answer.ok) throw new ApiError("The rain forecast isn't available.", answer.status);
  return answer.json();
}

/** All heights of Switzerland, about 2 MB, as the server packs them. */
export async function heightGrid(): Promise<ArrayBuffer> {
  const answer = await fetch("/api/heights");
  if (!answer.ok) throw new ApiError("The heights aren't available.", answer.status);
  return answer.arrayBuffer();
}

/** That of whoever runs this instance. Without an answer, there is no link. */
export async function legalNotice(): Promise<string | null> {
  try {
    const answer = await fetch("/api/host");
    return answer.ok ? (await answer.json()).legal_url : null;
  } catch {
    return null;
  }
}
