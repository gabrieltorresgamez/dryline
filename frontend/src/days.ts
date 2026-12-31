import type { DayOutlook } from "./api";
import { swissDate } from "./format";
import { agedRank, clock, isOld } from "./weather";

const DAYS = 5; // As far as the forecast reaches

const later = (date: string, days: number) =>
  new Date(Date.parse(`${date}T12:00Z`) + days * 864e5).toISOString().slice(0, 10);

/** From today, or from tomorrow if today is over or the chosen day comes right after these (FR56). */
export function nextDays(chosen: string, back: string, now = Date.now()): string[] {
  const today = swissDate(now);
  const isLater = clock(new Date(now).toISOString()) >= back || chosen === later(today, DAYS);
  return Array.from({ length: DAYS }, (_, i) => later(today, i + Number(isLater)));
}

/** Today if a ride that takes so long still ends in time, or else tomorrow. */
export function nextDay(back: string, seconds: number, now = Date.now()): string {
  const today = swissDate(now);
  const end = now + seconds * 1000;
  const fits = swissDate(end) === today && clock(new Date(end).toISOString()) <= back;
  return fits ? today : later(today, 1);
}

/** The first day on which the forecast reaches to the chosen one. */
export const forecastFrom = (chosen: string) => later(chosen, 1 - DAYS);

/** Old forecasts never look good (QR18). Gives back the same object as long as nothing got old. */
export function agedDays(found: DayOutlook[], now = Date.now()): DayOutlook[] {
  const isLost = ({ outlook, checked }: DayOutlook) =>
    outlook !== "unknown" && isOld({ is_old: false, checked, fetched: checked }, now);
  if (!found.some(isLost)) return found;
  return found.map((day) => {
    if (!isLost(day)) return day;
    const isGood = day.outlook !== "over";
    return { ...day, outlook: "unknown", rank: isGood ? agedRank(day.rank) : day.rank };
  });
}

export const noOutlook = (date: string): DayOutlook => ({
  date,
  outlook: "unknown",
  over: [],
  is_sunny: false,
  departure: "",
  checked: null,
  is_closed: false,
  warnings: [],
  rank: [Infinity],
});

const isBetter = (one: DayOutlook, other: DayOutlook) => {
  const [a, b] = [one, other].map(({ is_closed, rank }) => [Number(is_closed), ...rank]);
  const i = a!.findIndex((value, i) => value !== b![i]);
  return i >= 0 && a![i]! < (b![i] ?? Infinity);
};

/**
 * The better ride of each day, from several answers (FR56). An answer that is missing is unknown,
 * and an old one doesn't hide a new one.
 */
export const bestOf = (days: string[], ...parts: (DayOutlook[] | null | undefined)[]) =>
  days.flatMap((date): DayOutlook[] => {
    const all = parts.flatMap((part) =>
      agedDays(part ?? [noOutlook(date)]).filter((one) => one.date === date),
    );
    return all.length ? [all.reduce((best, one) => (isBetter(one, best) ? one : best))] : [];
  });

export type Look = "danger" | "sun" | "cloud" | "rain" | "cold" | "wind" | "unknown";

const DANGERS = { storm: "Storm possible", ice: "Ice possible", gusts: "Strong gusts" };
const OVER = { rain: ["rain", "Rain"], cold: ["cold", "Cold"], gusts: ["wind", "Gusts"] } as const;

/** About the best ride of the day. A danger comes first, also if the ride is dry (FR56). */
export function lookOf({ outlook, over, is_closed, is_sunny, warnings }: DayOutlook): {
  look: Look;
  word: string;
} {
  if (is_closed) return { look: "danger", word: "Closed" };
  for (const [name, word] of Object.entries(DANGERS))
    if ((warnings as string[]).includes(name)) return { look: "danger", word };
  if (outlook === "unknown") return { look: "unknown", word: "Unknown" };
  if (outlook === "over") {
    const [look, word] = OVER[over[0] ?? "rain"];
    return { look, word };
  }
  if (outlook === "within") return { look: "rain", word: "Within limits" };
  return { look: is_sunny ? "sun" : "cloud", word: "Dry" };
}
