import {
  ApiError,
  followTrack,
  rideOver,
  type Position,
  type Ride,
  type Roads,
  type Start,
  type Suggestions,
  type Waypoint,
} from "./api";
import { type Imported, thin } from "./gpx";
import { toSwissGrid } from "./swisstopo";

export const MAX_STOPS = 50; // The same as on the server.
const MAX_POINTS = 4000; // The same as on the server.
const SAME_PLACE = 200; // Metres

/** A ride over the rider's own waypoints. */
/** The name of a start that is only known from a file. */
export const IN_FILE = "First point of the file";

export interface Own {
  name: string;
  /** The name without anything from a private file. */
  publicName: string;
  waypoints: Waypoint[];
  /** null: back to the start. */
  end: Start | null;
  /** The ends of an opened file, which can be the rider's home. Never shared. */
  privatePlaces: Position[];
  /** What the rider has to know about an opened file. */
  notes: string[];
}

export function metres(a: Position, b: Position): number {
  const [x, y] = toSwissGrid(a);
  const [u, v] = toSwissGrid(b);
  return Math.hypot(x - u, y - v);
}

/** With the start and the end, in order. */
export function allStops({ waypoints, end }: Own, start: Start): Waypoint[] {
  const ends = [start, end ?? start].map((place) => ({ ...place, isPublic: false }));
  return [ends[0]!, ...waypoints, ends[1]!];
}

/** At the best time to leave, or exactly at the first one. */
export function calculate(
  own: Own,
  ride: Ride & { planned?: Position[] },
  isExact = false,
): Promise<Suggestions> {
  const stops = allStops(own, ride.start).map((stop) => stop.position);
  return rideOver(stops, isExact ? { ...ride, back: undefined } : ride, own.name);
}

/** Puts it where it makes the ride longer by the least. */
export function insert(own: Own, start: Start, added: Waypoint): Waypoint[] {
  const all = allStops(own, start).map((stop) => stop.position);
  const extra = (i: number) =>
    metres(all[i]!, added.position) +
    metres(added.position, all[i + 1]!) -
    metres(all[i]!, all[i + 1]!);
  let best = 0;
  for (let i = 1; i < all.length - 1; i++) if (extra(i) < extra(best)) best = i;
  return own.waypoints.toSpliced(best, 0, added);
}

/** The ride along an opened file. A start elsewhere adds the way there and back (FR25). */
export async function fromFile(
  file: Imported,
  chosen: Start | null,
  roads: Roads,
): Promise<{ own: Own; start: Start }> {
  const notes: string[] = [];
  if (file.more) notes.push("The file has more than one ride. Only the first one is used.");

  let stops = file.points;
  if (stops.every((point) => metres(point, stops[0]!) < 1)) {
    throw new ApiError("All points of this file are at the same place.");
  }
  if (!file.isRoute || stops.length > MAX_STOPS) {
    let line = stops;
    for (let off = 3; line.length > MAX_POINTS; off *= 2) line = thin(stops, off);
    const rounded = line.map((point) => point.map((value) => Number(value.toFixed(5))) as Position);
    const { stops: followed, missed_metres: missed } = await followTrack(rounded, roads);
    stops = followed;
    if (missed > 100) {
      notes.push(
        `When you opened the file, the ride took other roads for about ${Math.max(1, Math.round(missed / 1000))} km of it. No road that Dryline knows is there, or the file has too many turns.`,
      );
    }
  }
  const first = stops[0]!;
  const last = stops.at(-1)!;
  const fromChosen = chosen !== null && metres(chosen.position, first) > SAME_PLACE;
  const isLoop = metres(first, last) <= SAME_PLACE;
  const between = fromChosen ? stops : stops.slice(1, -1);
  const own: Own = {
    name: file.name,
    publicName: "Motorcycle ride",
    waypoints: between.map((position) => ({ name: "", position, isPublic: false })),
    privatePlaces: [file.points[0]!, file.points.at(-1)!],
    end: fromChosen || isLoop ? null : { name: "Last point of the file", position: last },
    notes,
  };
  return { own, start: chosen ?? { name: IN_FILE, position: first } };
}
