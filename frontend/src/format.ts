import type { PassStatus } from "./api";

export function duration(seconds: number): string {
  const minutes = Math.round(seconds / 60);
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  if (!hours) return `${rest} min`;
  return rest ? `${hours} h ${rest} min` : `${hours} h`;
}

export function kilometres(metres: number): string {
  return `${Math.round(metres / 1000)} km`;
}

/** Without what nearly every ride is called. Screen readers get the full name. */
export const shortName = (name: string) => name.replace(/^Round trip (over|through) /, "");

export function dayName(date: string): string {
  return new Date(`${date}T12:00`).toLocaleDateString("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
  });
}

/** With the year, because a pass status can be old. */
export function longDate(date: string): string {
  return new Date(date).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: "Europe/Zurich",
  });
}

export function isoDate(day: Date): string {
  const month = String(day.getMonth() + 1).padStart(2, "0");
  return `${day.getFullYear()}-${month}-${String(day.getDate()).padStart(2, "0")}`;
}

/** The date in Switzerland, also on a phone that is set to another time zone. */
export const swissDate = (now = Date.now()): string =>
  new Date(now).toLocaleDateString("sv-SE", { timeZone: "Europe/Zurich" });

/** Why a pass is closed, such as "closed, as of 1 July 2027". It can be both. */
export const reasons = ({ status, date, source, ban }: PassStatus) => [
  ...(status === "closed" ? [{ text: `closed, as of ${longDate(date!)}`, source }] : []),
  ...(ban
    ? [
        {
          text: `closed to motorcycles ${ban.when}, as of ${longDate(ban.date)}`,
          source: ban.source,
        },
      ]
    : []),
];

/** The source of a pass status is a page, or the name of the traffic feed. */
export const isLink = (source: string | null) => /^https?:/.test(source ?? "");

/** "10:05" and -20 give "09:45". */
export function minutesLater(time: string, minutes: number): string {
  const [hour, minute] = time.split(":").map(Number);
  const total = (hour! * 60 + minute! + minutes + 2 * 1440) % 1440;
  return `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
}

/** A number, or a range or time, with its unit. For `split`, which then has them at the odd places. */
export const MEASURE =
  /([−-]?\d+(?:[.,:]\d+)*(?:\s?[–/]\s?[−-]?\d+(?:[.,:]\d+)*)*(?:\s?(?:km\/h|mm\/h|km|min|m|h|°C|%)(?![a-z]))?)/;
