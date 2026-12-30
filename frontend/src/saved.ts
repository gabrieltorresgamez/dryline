import {
  DEFAULT_LIMITS,
  DEFAULT_ROADS,
  type FuelRange,
  HERE,
  type Limits,
  type Ride,
  type Roads,
  type Start,
  type Suggestions,
} from "./api";
import { type Copy, isStart } from "./copy";
import { thin } from "./gpx";
import { allStops, type Own } from "./own";
import type { Height } from "./swisstopo";

/** The range in kilometres, and the reserve in percent. */
export interface Bike {
  full: number | null;
  /** At the start. null: a full tank. */
  left: number | null;
  reserve: number;
}

/** What the rider enters besides the places and times. */
export interface Preferences {
  riding: number;
  /** "auto", or minutes. */
  breaks: string;
  roads: Roads;
  limits: Limits;
  bike: Bike;
}

export interface Entries extends Preferences {
  leave: string;
  back: string;
}

/** A ride on this device, as it was last seen. Everything in it can be shown without a network. */
export interface Saved {
  id: string;
  name: string;
  /** Kept until the rider deletes it. The others are the last ones that were opened. */
  isFavourite: boolean;
  /** When the ride and its forecast were last loaded. */
  loaded: string;
  found: Suggestions;
  /** null: opened from a link. */
  plan: { own: Own; ride: Ride } | null;
  hash: string | null;
}

export const RIDES = "dryline-rides";
const PREFERENCES = "dryline-preferences";
const VIEW = "dryline-view";
const PANEL = "dryline-panel";
const START = "dryline-start";
export const PASSPORT = "dryline-passport";
const MOST_OPENED = 5;
const MOST_HEIGHTS = 250;

export const DEFAULT_PREFERENCES: Preferences = {
  riding: 360,
  breaks: "auto",
  roads: DEFAULT_ROADS,
  limits: DEFAULT_LIMITS,
  bike: { full: null, left: null, reserve: 20 }, // FR10
};

function read<Kept>(key: string, otherwise: Kept): Kept {
  try {
    return JSON.parse(localStorage.getItem(key) ?? "null") ?? otherwise;
  } catch {
    return otherwise; // Blocked, or damaged.
  }
}

/** Gives back whether there was room for it, and storage is allowed at all. */
function write(key: string, value: unknown): boolean {
  try {
    localStorage.setItem(key, JSON.stringify(value));
    return true;
  } catch {
    return false;
  }
}

function remove(key: string): void {
  try {
    localStorage.removeItem(key);
  } catch {
    // Storage is blocked, so there is nothing.
  }
}

export const loadRides = () => read<Saved[]>(RIDES, []);

/** With the usual values for what an older version didn't know. */
export function loadPreferences(): Preferences {
  // Older versions kept the times too. Now the form starts with the next daylight (FR1).
  const { leave, back, ...kept } = read<Partial<Entries>>(PREFERENCES, {});
  return {
    ...DEFAULT_PREFERENCES,
    ...kept,
    roads: { ...DEFAULT_ROADS, ...kept.roads },
    limits: { ...DEFAULT_LIMITS, ...kept.limits },
    // What was left in the tank last time says nothing about today.
    bike: { ...DEFAULT_PREFERENCES.bike, ...kept.bike, left: null },
  };
}

/** As the server wants it. */
export const fuelOf = ({ full, left, reserve }: Bike): FuelRange | null =>
  full ? { full_km: full, remaining_km: left ?? full, reserve: reserve / 100 } : null;

/** As the rider entered it. */
export const bikeOf = (fuel: FuelRange | null): Bike =>
  fuel
    ? {
        full: fuel.full_km,
        left: fuel.remaining_km === fuel.full_km ? null : fuel.remaining_km,
        reserve: Math.round(fuel.reserve * 100),
      }
    : DEFAULT_PREFERENCES.bike;

/** Whether the rider's settings are on this device. */
export const isKept = () => read<object | null>(PREFERENCES, null) !== null;

export const keepPreferences = ({ riding, breaks, roads, limits, bike }: Preferences) =>
  write(PREFERENCES, { riding, breaks, roads, limits, bike } satisfies Preferences);

export const keepView = (isSimple: boolean) => write(VIEW, isSimple ? "simple" : "full");

/** Whether the rider sees fewer options, as new riders do (FR52). Whoever kept something before
 * there was a choice has the full view. */
export function loadView(): boolean {
  const kept = read<string | null>(VIEW, null);
  return kept === null ? isFirstVisit() : kept === "simple";
}

/** Whoever closed the welcome or searched has a view, and those before had settings or rides (FR55). */
export const isFirstVisit = () =>
  read<string | null>(VIEW, null) === null && !isKept() && !loadRides().length;

/** The ids of the ridden passes (FR58). Also those that this version doesn't know. */
export function loadStamps(): string[] {
  const kept = read<unknown>(PASSPORT, []);
  return Array.isArray(kept) ? kept.filter((one) => typeof one === "string") : [];
}

export const keepStamps = (stamps: string[]) => write(PASSPORT, stamps);

/** Of the last search. The rider is somewhere else by the next visit. */
export const keepStart = ({ name, position }: Start) =>
  write(START, { name: name === HERE ? "Your last location" : name, position } satisfies Start);

export function loadStart(): Start | null {
  const kept = read<unknown>(START, null);
  return isStart(kept) ? (kept as Start) : null;
}

export const keepPanel = (width: number) => write(PANEL, width);

/** The width that the rider chose for the panel, in px. */
export function loadPanel(): number | null {
  const kept = read<unknown>(PANEL, null);
  return typeof kept === "number" && Number.isFinite(kept) && kept > 0 ? kept : null;
}

/** The same stops and roads are the same ride, also on another day. */
export function rideId(own: Own, ride: Ride): string {
  return JSON.stringify([allStops(own, ride.start).map((stop) => stop.position), ride.roads]);
}

/** Adds the ride, or updates it. Gives back the new list, or null if it can't be kept. */
export function keep(rides: Saved[], added: Saved): Saved[] | null {
  const before = rides.find(({ id }) => id === added.id);
  const loops = added.found.loops.map((loop) => ({ ...loop, line: thin(loop.line) }));
  const kept: Saved = {
    ...added,
    name: before?.name ?? added.name,
    isFavourite: added.isFavourite || (before?.isFavourite ?? false),
    found: { ...added.found, loops },
  };
  const all = [kept, ...rides.filter(({ id }) => id !== added.id)];
  const opened = all.filter((one) => !one.isFavourite).slice(0, MOST_OPENED);
  const now = all.filter((one) => one.isFavourite || opened.includes(one));
  return write(RIDES, now) ? now : null;
}

/** Fewer than on the screen, because the browser has little room. */
export function addHeights(rides: Saved[], id: string, points: Height[]): Saved[] {
  const step = Math.ceil(points.length / MOST_HEIGHTS);
  const heights = points
    .filter((_, i) => i % step === 0 || i === points.length - 1)
    .map(({ distance, height }) => ({
      distance: Math.round(distance),
      height: Math.round(height),
    }));
  const now = rides.map((one) => {
    if (one.id !== id) return one;
    return { ...one, found: { ...one.found, loops: [{ ...one.found.loops[0]!, heights }] } };
  });
  return write(RIDES, now) ? now : rides;
}

export function drop(rides: Saved[], id: string): Saved[] {
  const now = rides.filter((one) => one.id !== id);
  write(RIDES, now);
  return now;
}

export function dropEverything(): void {
  for (const key of [RIDES, PREFERENCES, VIEW, PANEL, PASSPORT, START, "theme"]) remove(key);
}

export const everything = () =>
  JSON.stringify(
    {
      rides: loadRides(),
      preferences: loadPreferences(),
      view: loadView() ? "simple" : "full",
      panel: loadPanel(),
      passes: loadStamps(),
      start: loadStart(),
    },
    null,
    2,
  );

/**
 * Adds the rides and passes of a copy (FR29). Those on the device stay, and the settings come from
 * the copy. Gives back how many were added, or null if there is no room for all.
 */
export function addCopy(copy: Copy): { rides: number; passes: number } | null {
  const [rides, stamps] = [loadRides(), loadStamps()];
  const isNew = ({ id }: Saved, i: number, all: Saved[]) =>
    ![...rides, ...all.slice(0, i)].some((one) => one.id === id);
  /** A ride that was only opened here, but saved in the copy, is a saved one again. */
  const saved = (one: Saved) => {
    const other = !one.isFavourite && copy.rides.find((it) => it.id === one.id && it.isFavourite);
    return other ? { ...one, name: other.name, isFavourite: true } : one;
  };
  const all = [...rides.map(saved), ...copy.rides.filter(isNew)];
  const opened = all.filter((one) => !one.isFavourite).slice(0, MOST_OPENED);
  const now = all.filter((one) => one.isFavourite || opened.includes(one));
  const passes = [...new Set([...stamps, ...(copy.passes ?? [])])];
  const changes: [string, unknown][] = [
    [RIDES, now],
    [PASSPORT, passes],
    [PREFERENCES, copy.preferences],
  ];
  if (copy.view) changes.push([VIEW, copy.view]);
  if (copy.panel) changes.push([PANEL, copy.panel]);
  if (copy.start) changes.push([START, copy.start]);
  const before = changes.map(([key]) => [key, read<unknown>(key, null)] as const);
  if (!changes.every(([key, value]) => write(key, value))) {
    for (const [key] of before) remove(key); // Makes room, so that all of it fits again.
    for (const [key, value] of before) if (value !== null) write(key, value);
    return null;
  }
  return {
    rides: now.filter((one) => !rides.includes(one)).length,
    passes: passes.length - stamps.length,
  };
}
