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

/** Today if it is a Saturday, otherwise the next one. */
export function nextSaturday(today: Date): string {
  const day = new Date(today);
  day.setDate(day.getDate() + ((6 - day.getDay() + 7) % 7));
  return isoDate(day);
}

/** The source of a pass status is a page, or the name of the traffic feed. */
export const isLink = (source: string | null) => /^https?:/.test(source ?? "");

/** "10:05" and -20 give "09:45". */
export function minutesLater(time: string, minutes: number): string {
  const [hour, minute] = time.split(":").map(Number);
  const total = (hour! * 60 + minute! + minutes + 2 * 1440) % 1440;
  return `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
}
