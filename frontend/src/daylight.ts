import type { Position } from "./api";
import { swissDate } from "./format";
import { sunAt } from "./shadows";
import { clock } from "./weather";

const MIDDLE: Position = [8.2, 46.8]; // Of Switzerland, because the start isn't known yet
const HORIZON = -0.83; // Degrees, when the upper edge of the sun is there
const LEAST = 120; // Minutes that are worth a ride
const MINUTE = 60_000;

export interface Daylight {
  date: string;
  leave: string;
  back: string;
}

const minutesOf = (time: number) => {
  const [hours, minutes] = clock(new Date(time).toISOString()).split(":").map(Number);
  return hours! * 60 + minutes!;
};
const written = (minutes: number) =>
  `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;

/** Sunrise to the nearest half hour, and sunset rounded down, in Swiss minutes of the day. */
function daylight(date: string): [rise: number, set: number] {
  const noon = Date.parse(`${date}T11:30Z`);
  const [rise, set] = [-1, 1].map((step) => {
    let time = noon;
    while (sunAt(MIDDLE, new Date(time))[1] > HORIZON) time += step * MINUTE;
    return minutesOf(time);
  });
  return [Math.round(rise! / 30) * 30, Math.floor(set! / 30) * 30];
}

/** What is left of today if that is enough for a ride, or else tomorrow, from sunrise to sunset. */
export function nextDaylight(now = Date.now()): Daylight {
  const today = swissDate(now);
  const [rise, set] = daylight(today);
  const leave = Math.max(rise, Math.round((minutesOf(now) + 60) / 30) * 30);
  if (set - leave >= LEAST) return { date: today, leave: written(leave), back: written(set) };
  return tomorrow(now);
}

/** From sunrise to sunset. */
export function tomorrow(now = Date.now()): Daylight {
  const date = swissDate(Date.parse(`${swissDate(now)}T12:00Z`) + 1440 * MINUTE);
  const [first, last] = daylight(date);
  return { date, leave: written(first), back: written(last) };
}
