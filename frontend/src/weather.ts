import type { Loop, Part } from "./api";

export const rain = (value: number) => `${value.toFixed(1)} mm/h`;
export const degrees = (value: number) => `${Math.round(value)} °C`.replace("-", "−");

/** Always in Swiss time, also for a rider who plans from abroad. */
export function clock(iso: string): string {
  return new Date(iso).toLocaleTimeString("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Europe/Zurich",
  });
}

/** With the day, because an old forecast can be from yesterday. */
export function dayAndClock(iso: string): string {
  const day = new Date(iso).toLocaleDateString("en-GB", {
    weekday: "long",
    timeZone: "Europe/Zurich",
  });
  return `${day}, ${clock(iso)}`;
}

const known = (values: (number | null)[]) => values.filter((value) => value !== null);

/** The part with the highest value. */
function worst(parts: Part[], value: (part: Part) => number | null): Part | undefined {
  return parts.filter((part) => value(part) !== null).sort((a, b) => value(b)! - value(a)!)[0];
}

export const isKnown = (parts: Part[]) => parts.some((part) => part.rain !== null);

/** One sentence that gives the reason for the order (FR14, FR15). */
export function outlook({ forecast }: Loop, beyond: boolean): string {
  const { parts, top_temperature: top } = forecast;
  const chances = known(parts.map((part) => part.rain_probability));
  const atTheTop = top === null ? "" : ` ${degrees(top)} at the highest point.`;
  if (forecast.outlook === "dry") {
    const most = Math.max(...chances);
    const chance = chances.length ? `, with ${most ? "up to " : ""}${most}% chance of rain` : "";
    return `Dry all the way${chance}.${atTheTop}`;
  }
  // Without this, missing warnings would look like safe conditions (QR18).
  const gaps = forecast.has_gaps ? " Part of the forecast is missing." : "";
  const wettest = worst(parts, (part) => part.rain);
  if (forecast.outlook === "wet" && wettest) {
    const chance = wettest.rain_probability === null ? "" : ` (${wettest.rain_probability}%)`;
    const start = clock(parts.find((part) => part.rain)!.earliest);
    return `Over your limit: rain from around ${start}, up to ${rain(wettest.rain!)}${chance}.${atTheTop}${gaps}`;
  }
  if (forecast.is_old) return "The forecast is old, so it may rain.";
  if (beyond) {
    return isKnown(parts)
      ? "The forecast doesn't reach to the end of the ride yet, so it may rain."
      : "No forecast is available yet.";
  }
  return isKnown(parts)
    ? "Part of the forecast is missing, so it may rain."
    : "The forecast isn't available right now, so it may rain.";
}

/** Warnings about what is known. Missing values are said by the outlook. */
export function hazards({ forecast: { parts } }: Loop): { title: string; text: string }[] {
  const found = [];
  const storm = parts.find((part) => part.thunderstorm);
  if (storm) {
    found.push({ title: "Thunderstorm possible", text: `From around ${clock(storm.earliest)}.` });
  }
  const icy = parts.filter((part) => part.ice);
  const coldest = worst(icy, (part) => (part.temperature === null ? null : -part.temperature));
  if (coldest) {
    found.push({
      title: "Ice possible",
      text: `Down to ${degrees(coldest.temperature!)} on the road, around ${clock(coldest.earliest)}.`,
    });
  }
  const windy = worst(
    parts.filter((part) => part.strong_gusts),
    (part) => part.gusts,
  );
  if (windy) {
    found.push({
      title: "Strong gusts",
      text: `Up to ${Math.round(windy.gusts!)} km/h, around ${clock(windy.earliest)}.`,
    });
  }
  return found;
}
