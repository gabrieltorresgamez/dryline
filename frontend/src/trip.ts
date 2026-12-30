import {
  isClosed,
  type Limits,
  type Loop,
  makeLoops,
  type Part,
  type Position,
  type Ride,
  type Roads,
  type Start,
  type Suggestions,
} from "./api";
import { kilometres, longDate, minutesLater, swissDate } from "./format";
import { thin } from "./gpx";
import { calculate, metres, type Own } from "./own";
import { hours, KINDS } from "./Stops.svelte";
import { toSwissGrid } from "./swisstopo";
import { warnings } from "./warnings";
import { aged, clock, degrees, isOld, partAt, readoutAt, worst } from "./weather";

const SAME_ROAD = 200; // Metres. A ride can use one road twice.
const REACHED = 300;
const MOST_POINTS = 750; // The server takes 800, and 20 KB in all.

/** How far along the line, for every place where it comes closest. */
function along(line: Position[], place: Position, from = 0): { closest: number; at: number[] } {
  const [x, y] = toSwissGrid(place);
  const found: { off: number; at: number }[] = [];
  let ridden = 0;
  let a = toSwissGrid(line[0]!);
  for (const point of line.slice(1)) {
    const b = toSwissGrid(point);
    const [dx, dy] = [b[0] - a[0], b[1] - a[1]];
    const length = Math.hypot(dx, dy);
    const part = length
      ? Math.min(1, Math.max(0, ((x - a[0]) * dx + (y - a[1]) * dy) / length ** 2))
      : 0;
    const at = ridden + part * length;
    if (at >= from) found.push({ off: Math.hypot(a[0] + part * dx - x, a[1] + part * dy - y), at });
    ridden += length;
    a = b;
  }
  const closest = found.reduce((least, { off }) => Math.min(least, off), Infinity);
  return {
    closest,
    at: found.filter(({ off }) => off <= closest + SAME_ROAD).map(({ at }) => at),
  };
}

/** How far the rider is by the plan, in metres. */
export function planned({ metres, forecast }: Loop, now: number): number {
  const leave = Date.parse(forecast.departure);
  const share = (now - leave) / (Date.parse(forecast.back) - leave);
  return metres * Math.min(1, Math.max(0, share));
}

/** Whether the rider has left by the plan, and isn't back yet. */
export const isUnderway = ({ forecast }: Loop, now: number) =>
  Date.parse(forecast.departure) <= now && now < Date.parse(forecast.back);

/** In metres. Where a road is ridden twice, the time decides, or the rider says "on the way out". */
export function riddenTo(loop: Loop, here: Position, now: number, isOut = false): number {
  const by = isOut ? 0 : planned(loop, now);
  const off = (at: number) => Math.abs(at - by);
  return along(loop.line, here).at.reduce((a, b) => (off(b) < off(a) ? b : a), Infinity);
}

/** The stops that the rider hasn't reached yet. */
export function ahead<Stop extends { position: Position }>(
  { line }: Loop,
  stops: Stop[],
  ridden: number,
): Stop[] {
  let before = 0;
  return stops.filter(({ position }) => {
    before = along(line, position, before).at[0] ?? before;
    return before > ridden + REACHED;
  });
}

/** Whether to look for something better: too much rain, a danger, or a closed road. */
export const isTrouble = (loop: Loop) =>
  ["over", "unknown"].includes(loop.forecast.outlook) || warnings(loop).length > 0;

export function isBetter(one: Loop, other: Loop): boolean {
  if (isClosed(one)) return false; // Waiting for a closed road is no way to go on.
  if (isClosed(other)) return true;
  const [a, b] = [one.forecast.rank, other.forecast.rank];
  const i = a.findIndex((value, i) => value !== b[i]);
  // More sun or less of the same road, the last two values, are no reason to change the way.
  if (i >= 0 && i < a.length - 2) return a[i]! < b[i]!;
  const isUnknown = ({ passes }: Loop) => passes.some(({ status }) => status === "unknown");
  return !isUnknown(one) && isUnknown(other);
}

/** A ride that has begun. */
export interface Trip {
  own: Own;
  /** As it was planned. */
  loop: Loop;
  start: Start;
  roads: Roads;
  /** Without breaks if the rider planned none. */
  breakMinutes: number | null;
  /** When the rider wants to be back, such as "17:00". null: nobody said so. */
  back: string | null;
}

export const PLAN = "rest";
export const LATER = "rest-later";

/** The rest of the line, with few enough points for the server. */
export function restOf(line: Position[], ridden: number): Position[] {
  let before = 0;
  const first = line.findIndex((point, i) => {
    if (i) before += metres(line[i - 1]!, point);
    return before > ridden;
  });
  if (first < 0) return [];
  const rest = line.slice(Math.max(0, first - 1));
  let few = rest;
  // 240 km over passes end up at most 40 m off. The server counts 150 m as on the road.
  for (let off = 20; few.length > MOST_POINTS; off *= 1.1) few = thin(rest, off);
  return few.map((point) => point.map((value) => Number(value.toFixed(5))) as Position);
}

/** What the rider's navigation still leads to, if this ride goes around it. */
function closedOnPlan(way: Loop): string | undefined {
  const place = way.closed_on_plan;
  if (!place || isClosed(way)) return undefined; // Then its own warnings say it.
  return place.name
    ? `The ${place.name} is closed${place.ban ? ` to motorcycles ${place.ban.when}` : ""}`
    : `A road is closed ${inKilometres(place.metres)}`;
}

const inMinutes = (time: string) => Number(time.slice(0, 2)) * 60 + Number(time.slice(3, 5));

/** The rest of the ride leaving now, and up to two better ways if it needs them (FR20). */
export async function waysOn(
  { own, loop, start, roads, breakMinutes, back }: Trip,
  limits: Limits,
  here: Position,
  signal: AbortSignal,
  isOut = false,
): Promise<Suggestions> {
  const now = Date.now();
  const leave = clock(new Date(now).toISOString());
  const ridden = riddenTo(loop, here, now, isOut);
  const left = {
    ...own,
    waypoints: ahead(loop, own.waypoints, ridden),
    end: own.end ?? start,
  };
  const asked: Ride & { planned: Position[] } = {
    start: { name: "Where you are", position: here },
    end: left.end,
    date: swissDate(now),
    leave,
    back: "23:59",
    maxRidingMinutes: 0,
    breakMinutes: breakMinutes === 0 ? 0 : null, // Those before are over.
    roads,
    limits: { ...limits, is_riding_first: false }, // At a stop, a danger counts before the fun.
    planned: restOf(loop.line, ridden),
    fuel: null, // Nobody knows what is left in the tank now.
  };
  const answer = aged(await calculate(left, asked, true), now);
  const plan = { ...answer.loops[0]!, id: PLAN, name: "As planned" };
  const detour = closedOnPlan(plan);
  const early = ahead(loop, own.waypoints, riddenTo(loop, here, now, true));
  const found = { ...answer, detour, skipped: early.length - left.waypoints.length };
  if (!isTrouble(plan)) return { ...found, loops: [plan], avoids_unknown: false };

  // Some time to wait for better weather, also if the rider is late.
  const least = inMinutes(leave) + (plan.riding_seconds + plan.break_seconds) / 60 + 30;
  const until = Math.min(Math.max(inMinutes(back ?? "00:00"), least), 24 * 60 - 1);
  asked.back = minutesLater("00:00", Math.ceil(until));
  asked.maxRidingMinutes = Math.max(30, Math.ceil(plan.riding_seconds / 60) + 10);
  const [later, made] = await Promise.allSettled([
    until >= least ? calculate(left, asked) : null,
    all(makeLoops(asked, [], signal)),
  ]);
  const good = (one: PromiseSettledResult<Suggestions | null>) =>
    (one.status === "fulfilled" && one.value ? aged(one.value, now).loops : [])
      .filter((loop) => isBetter(loop, plan))
      .reduce<Loop[]>(([best], loop) => [best && !isBetter(loop, best) ? best : loop], []);
  const better = [
    ...good(made),
    ...good(later)
      // Something else closes until then.
      .filter((later) => detour || !closedOnPlan(later))
      .map((loop) => ({ ...loop, id: LATER })),
  ];
  return {
    ...found,
    loops: [...better.sort((a, b) => Number(isBetter(b, a)) - Number(isBetter(a, b))), plan],
    is_partial: [later, made].some(({ status }) => status === "rejected"),
    avoids_unknown: made.status === "fulfilled" && made.value.avoids_unknown,
  };
}

async function all(parts: AsyncGenerator<Suggestions>): Promise<Suggestions> {
  let found: Suggestions | undefined;
  for await (const part of parts)
    found = found ? { ...part, loops: [...found.loops, ...part.loops] } : part;
  return found!;
}

const inKilometres = (metres: number) =>
  metres < 1000 ? "right ahead" : `in ${kilometres(metres)}`;
const NEAR_PASS = 1500; // Metres, so that weather right before or after a pass is named after it.

/** With how far each is from the start. A pass can be ridden twice. */
const passesOn = ({ line, passes }: Loop) =>
  passes.map((pass) => ({
    ...pass,
    // Rides saved by an older version don't know the place.
    at: pass.lon === undefined ? [] : along(line, [pass.lon, pass.lat!]).at,
  }));

/** What the rider has to know first about the rest of the ride. Never "dry" if in doubt (QR18). */
export function headline(loop: Loop, isLoop: boolean): string {
  const { parts, outlook, over, wet, sunset, has_gaps: hasGaps } = loop.forecast;
  const found = warnings(loop).map(({ title }) => title);
  const passes = passesOn(loop);
  const where = (part: Part) => {
    const pass = passes.find(({ at }) =>
      at.some(
        (metres) => metres >= part.from_metres - NEAR_PASS && metres <= part.to_metres + NEAR_PASS,
      ),
    );
    const place = pass ? `on the ${pass.name}` : inKilometres(part.from_metres);
    return `${place} around ${clock(part.earliest)}`;
  };
  const closed = passes.find(({ status }) => status === "closed");
  if (closed) return `The ${closed.name} is closed`;
  const banned = passes.find(({ ban }) => ban);
  if (banned) return `The ${banned.name} is closed to motorcycles when you get there`;
  if (loop.closed_road) return `A road is closed ${inKilometres(loop.closed_road.metres)}`;
  const storm = parts.find((part) => part.thunderstorm);
  if (storm) return `Thunderstorm ${where(storm)}`;
  const icy = parts.find((part) => part.ice);
  if (icy) return `Ice possible ${where(icy)}`;
  const windy = parts.find((part) => part.strong_gusts);
  if (windy) return `Strong gusts ${where(windy)}`;
  const rainy = parts.find((part) => part.rain);
  if (rainy && outlook === "over") return `Rain ${where(rainy)}`;
  if (over.includes("cold")) {
    const coldest = worst(parts, ({ temperature }) =>
      temperature === null ? null : -temperature,
    )!;
    return `${degrees(coldest.temperature!)} ${where(coldest)}`;
  }
  if (over.includes("gusts")) return `Gusts ${where(worst(parts, (part) => part.gusts)!)}`;
  if (isOld(loop.forecast)) return "The forecast is old, so it may rain";
  if (hasGaps || outlook === "unknown" || wet?.metres === null)
    return "The weather isn't fully known, so it may rain";
  const unknown = passes.find(({ status }) => status === "unknown");
  if (unknown) return `The ${unknown.name} may be closed`;
  if (loop.possible_closures.length || loop.unknown_heights.length)
    return "A road ahead may be closed";
  if (wet) return `Wet roads possible ${inKilometres(wet.metres!)}`;
  if (sunset) return `The sun sets at ${clock(sunset)}, before the end`;
  if (found.length) return "Something ahead needs your attention";
  if (outlook === "within") return `Rain within your limits ${rainy ? where(rainy) : "ahead"}`;
  return isLoop ? "Dry all the way home" : "Dry all the way";
}

/** Something that the rider gets to, from here on. */
export interface Next {
  /** null: the time isn't known. */
  time: string | null;
  name: string;
  about: string[];
}

/** The passes, the next fuel station, and the end, after this many metres (FR20). */
export function whatsNext(loop: Loop, from: number, end: string): Next[] {
  const { parts, back, is_old } = loop.forecast;
  const partOn = (metres: number) => partAt(loop, metres / loop.metres);
  const when = (part?: Part) =>
    part
      ? clock(new Date((Date.parse(part.earliest) + Date.parse(part.latest)) / 2).toISOString())
      : null;
  const passes = passesOn(loop)
    .filter(({ at }) => !at.length || at.some((metres) => metres >= from))
    .map(({ at, name, status, date, ban }) => {
      const metres = at.find((metres) => metres >= from) ?? Infinity;
      const part = metres < Infinity ? partOn(metres) : undefined;
      const weather = part && readoutAt(part, is_old);
      const said = { open: "Open", closed: "Closed", unknown: "Status unknown" }[status];
      return {
        metres,
        time: when(part),
        name,
        about: [
          date && status !== "unknown" ? `${said}, as of ${longDate(date)}` : said,
          ...(ban ? [`Closed to motorcycles ${ban.when}, as of ${longDate(ban.date)}`] : []),
          weather
            ? [`Rain ${weather.rain}`, weather.temperature, ...weather.notes].join(", ")
            : "Weather unknown",
        ],
      };
    });
  const station = loop.places.find(
    ({ kind, metres, is_open }) => kind === "fuel" && metres > from && is_open !== false,
  );
  const fuel = station && {
    metres: station.metres,
    time: when(partOn(station.metres)),
    name: station.name === KINDS.fuel ? station.name : `Fuel: ${station.name}`,
    about: [`${kilometres(station.metres - from)} from here`, hours(station)],
  };
  return [
    ...[...passes, ...(fuel ? [fuel] : [])].sort((a, b) => a.metres - b.metres),
    ...(fuel ? [] : [{ time: null, name: "No fuel station is known ahead", about: [] }]),
    { time: parts.length ? clock(back) : null, name: end, about: [] },
  ];
}

export function whereAmI(): Promise<Position> {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) return reject(new Error("no location"));
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => resolve([coords.longitude, coords.latitude]),
      reject,
      { timeout: 10_000, maximumAge: 60_000 },
    );
  });
}
