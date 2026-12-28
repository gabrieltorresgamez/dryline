import type { Forecast, Loop, Part, PassStatus, Suggestions } from "./api";
import { swissDate } from "./format";

export const OLD_AFTER = 3 * 60 * 60 * 1000; // The same as on the server (QR18).

export const rain = (value: number) => `${value.toFixed(1)} mm/h`;
/** 3.4 would round to 3, where possible ice starts, and look like a missing warning. */
export const degrees = (value: number) =>
  `${value > 3 && value < 3.5 ? value.toFixed(1) : Math.round(value)} °C`.replace("-", "−");

/** Always in Swiss time, also for a rider who plans from abroad. */
export function clock(iso: string): string {
  return new Date(iso).toLocaleTimeString("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Europe/Zurich",
  });
}

/** With the date, because old data can be from last week. */
export function dayAndClock(iso: string): string {
  const day = new Date(iso).toLocaleDateString("en-GB", {
    weekday: "long",
    day: "numeric",
    month: "long",
    timeZone: "Europe/Zurich",
  });
  return `${day}, ${clock(iso)}`;
}

/** A pass that was open may be closed by now if nobody has checked again (QR18). */
function withoutExpired(found: Suggestions, today: string): Suggestions {
  const isExpired = (pass: PassStatus) =>
    pass.status === "open" && pass.expires !== null && today > pass.expires;
  if (!found.loops.some((loop) => loop.passes.some(isExpired))) return found;
  const none = { status: "unknown", source: null, date: null, expires: null } as const;
  const loops = found.loops.map((loop) => ({
    ...loop,
    passes: loop.passes.map((pass) => (isExpired(pass) ? { ...pass, ...none } : pass)),
  }));
  return { ...found, loops };
}

/** Counts from when it was last known to be the newest, not from when it was fetched. */
export function isOld(
  { is_old, checked, fetched }: Pick<Forecast, "is_old" | "checked" | "fetched">,
  now = Date.now(),
): boolean {
  const known = checked ?? fetched;
  return is_old || (!!known && now - Date.parse(known) > OLD_AFTER);
}

/** The page can stay open for hours. Gives back the same object as long as nothing got old. */
/**
 * Behind the good ones, like on the server.
 * The sun of an old forecast doesn't count either. It comes last and is below 0.
 */
export const agedRank = (rank: number[]) => rank.with(0, 1).with(-1, Math.max(rank.at(-1)!, 0));

export function aged(before: Suggestions, now: number): Suggestions {
  const found = withoutExpired(before, swissDate(now));
  const { closures_checked: checked } = found;
  const closures_old = checked !== null && now - Date.parse(checked) > OLD_AFTER;
  let changed = closures_old !== (found.closures_old ?? false);
  const loops = found.loops.map((loop) => {
    const { is_old, outlook, rank } = loop.forecast;
    if (is_old || !isOld(loop.forecast, now)) return loop;
    changed = true;
    const isGood = outlook === "dry" || outlook === "within";
    const forecast = {
      ...loop.forecast,
      is_old: true,
      outlook: isGood ? ("unknown" as const) : outlook,
      rank: isGood ? agedRank(rank) : rank,
    };
    return { ...loop, forecast };
  });
  return changed ? { ...found, loops, closures_old } : found;
}

/** The part with the highest value. */
export function worst(parts: Part[], value: (part: Part) => number | null): Part | undefined {
  return parts.filter((part) => value(part) !== null).sort((a, b) => value(b)! - value(a)!)[0];
}

export const isKnown = (parts: Part[]) =>
  parts.some((part) => (part.rain ?? part.temperature ?? part.gusts ?? part.thunderstorm) !== null);

/** The most rain, always with its chance (FR15). */
export function mostRain(parts: Part[], hasGaps = false): string {
  const { rain: amount, rain_probability: chance } = worst(parts, (part) => part.rain)!;
  return `${hasGaps ? `${rain(amount!)} + gaps` : `up to ${rain(amount!)}`} (${chance === null ? "chance unknown" : `${chance}%`})`;
}

/** A chance from here on is marked in the chart, even where the forecast has no rain. */
export const SOME_CHANCE = 30; // %

/** Not if an hour is missing, because it could have rain (QR18). */
export const hasOnlyAChance = (part: Part) =>
  part.least_rain === 0 && part.rain === 0 && (part.rain_probability ?? 0) >= SOME_CHANCE;

/** From the least to the most rain in one part and its arrival window. */
export function rainRange({ rain: most, least_rain: least, is_complete }: Part): string {
  if (most === null) return "unknown";
  if (least === null || least === undefined) {
    if (most) return `up to ${rain(most)}`;
    return is_complete ? rain(0) : `${rain(0)}, partly unknown`; // Never "up to 0.0" (QR18).
  }
  return least < most ? `${least.toFixed(1)}–${rain(most)}` : rain(most);
}

const DIRECTIONS = "north north-east east south-east south south-west west north-west".split(" ");

/** "12 km/h from the south-west" */
export function windOf({ wind, wind_from: from }: Part): string {
  if (typeof wind !== "number" || typeof from !== "number") return "unknown";
  return wind ? `${wind} km/h from the ${DIRECTIONS[Math.round(from / 45) % 8]}` : "0 km/h";
}

const SUN = {
  sunny: "mostly sunny",
  mixed: "some sun",
  cloudy: "cloudy",
  part_shadow: "partly in mountain shadow",
  shadow: "in mountain shadow",
  dark: "dark",
};
export const sunOf = (part: Part) => (part.sun ? SUN[part.sun] : "sun unknown");

/** What the sun does in most of each of a few equal stretches, or the less sunny of two. */
export function sunAlong(parts: Part[], metres: number, count: number): (Part["sun"] | null)[] {
  const looks = ["dark", "shadow", "cloudy", "part_shadow", "mixed", "sunny"] as const;
  return stretches(parts, metres, count).map((there) => {
    if (!there.length || there.some((part) => !part.sun)) return null;
    const often = (look: Part["sun"]) => there.filter((part) => part.sun === look).length;
    return looks.toSorted((a, b) => often(b) - often(a))[0]!;
  });
}

function stretches(parts: Part[], metres: number, count: number): Part[][] {
  return Array.from({ length: count }, (_, i) => {
    const [from, to] = [(i / count) * metres, ((i + 1) / count) * metres];
    return parts.filter((part) => part.from_metres < to && part.to_metres > from);
  });
}

/** The strongest wind in each of a few equal stretches. Undefined: not known everywhere there. */
export function windAlong(parts: Part[], metres: number, count: number): (Part | undefined)[] {
  return stretches(parts, metres, count).map((there) => {
    if (there.some((part) => windOf(part) === "unknown")) return undefined;
    return worst(there, (part) => part.wind!);
  });
}

export const partAt = ({ metres, forecast: { parts } }: Loop, share: number): Part | undefined =>
  parts.find(({ to_metres: end }) => share * metres <= end) ?? parts.at(-1);

const COMPASS = "N NE E SE S SW W NW".split(" ");
/** "SW 12 / 31 km/h". Each of the two can be unknown. */
function windAndGusts(wind?: number | null, gusts?: number | null, from?: number | null): string {
  if (typeof wind !== "number" && typeof gusts !== "number") return "unknown";
  const side = wind && typeof from === "number" ? `${COMPASS[Math.round(from / 45) % 8]} ` : "";
  const [mean, most] = [wind, gusts].map((value) =>
    typeof value === "number" ? String(Math.round(value)) : "unknown",
  );
  return most === "unknown" ? `${side}${mean} km/h / unknown` : `${side}${mean} / ${most} km/h`;
}

const SKY = { ...SUN, part_shadow: "part shadow", shadow: "in shadow" };
/** Shown above the chart, with the same cells for one place and for the whole ride. */
export interface Readout {
  arrival: string;
  rain: string;
  temperature: string;
  wind: string;
  sky: string;
  /** What makes the values less certain (QR18). */
  notes: string[];
}

const notes = (hasGaps: boolean, isOld: boolean) => [
  ...(hasGaps ? ["Gaps in the forecast"] : []),
  ...(isOld ? ["Old forecast"] : []),
];

export function readoutAt(part: Part, isOld: boolean): Readout {
  const { rain_probability: chance } = part;
  return {
    arrival: `${clock(part.earliest)}–${clock(part.latest)}`,
    rain:
      part.rain === null
        ? "unknown"
        : `${part.is_complete ? rainRange(part) : `${rain(part.rain)} + gaps`} (${chance === null ? "chance ?" : `${chance}%`})`,
    temperature: part.temperature === null ? "unknown" : degrees(part.temperature),
    wind: windAndGusts(part.wind, part.gusts, part.wind_from),
    sky: part.sun ? SKY[part.sun] : "unknown",
    notes: notes(!part.is_complete, isOld),
  };
}

export function readoutOf({ forecast: { parts, has_gaps, is_old } }: Loop): Readout {
  const known = (value: (part: Part) => number | null | undefined) =>
    parts.map(value).filter((one) => typeof one === "number");
  const [temperatures, winds, gusts] = [
    known((part) => part.temperature),
    known((part) => part.wind),
    known((part) => part.gusts),
  ];
  const most = (values: number[]) => (values.length ? Math.max(...values) : null);
  const chances = parts.map((part) => part.rain_probability);
  const [coldest, warmest] = [Math.min(...temperatures), Math.max(...temperatures)].map(degrees);
  const skies = new Set(parts.map((part) => part.sun ?? null));
  const [sky] = skies;
  const wind = windAndGusts(most(winds), most(gusts));
  const isPartial =
    parts.length > 0 &&
    ([temperatures, winds, gusts].some(({ length }) => length < parts.length) || skies.has(null));
  return {
    arrival: parts.length
      ? `${clock(parts[0]!.earliest)}–${clock(parts.at(-1)!.latest)}`
      : "unknown",
    rain: parts.some((part) => part.rain)
      ? mostRain(parts, has_gaps)
      : !isKnown(parts)
        ? "unknown"
        : has_gaps
          ? "not fully known"
          : `${rain(0)} (${chances.includes(null) ? "chance ?" : `up to ${most(chances as number[])}%`})`,
    temperature: !temperatures.length
      ? "unknown"
      : coldest === warmest
        ? coldest!
        : `${coldest!.replace(" °C", "")} to ${warmest}`,
    wind: wind === "unknown" ? wind : `up to ${wind}`,
    sky: skies.has(null) || !parts.length ? "unknown" : skies.size > 1 ? "varies" : SKY[sky!],
    notes: notes(has_gaps || isPartial, is_old),
  };
}

/** The worst that is known for one part of the ride. What is missing is named (QR18). */
export function conditions(part: Part, isOld: boolean): string[] {
  const { temperature, gusts, rain_probability: chance } = part;
  return [
    `${clock(part.earliest)}–${clock(part.latest)}`,
    part.rain === null
      ? "rain unknown"
      : `rain ${rainRange(part)} (${chance === null ? "chance unknown" : `${chance}%`})`,
    temperature === null ? "temperature unknown" : `down to ${degrees(temperature)}`,
    `wind ${part.wind ? "up to " : ""}${windOf(part)}`,
    gusts === null ? "gusts unknown" : `gusts up to ${Math.round(gusts)} km/h`,
    sunOf(part),
    ...(part.is_complete ? [] : ["gaps in the forecast"]),
    ...(isOld ? ["old forecast"] : []),
  ];
}

/** The highest chance, for a ride without rain (FR15). */
export function chanceOf(parts: Part[]): string {
  const chances = parts.map((part) => part.rain_probability);
  if (chances.includes(null)) return "but the chance of rain is unknown";
  const most = Math.max(...chances.map((chance) => chance!));
  return `with ${most ? "up to " : ""}${most}% chance of rain`;
}

/** One sentence that gives the reason for the order (FR14, FR15). Shorter on a card. */
export function outlook({ forecast }: Loop, isOnCard = false): string {
  const { parts, top_temperature: top, is_beyond: beyond } = forecast;
  const highest = isOnCard ? "top" : "highest point";
  const atTheTop = top === null ? "" : ` ${degrees(top)} at the ${highest}.`;
  const until = forecast.shadow_from;
  const after = until ? ` until around ${clock(until)}, then in mountain shadow` : "";
  const sunny = forecast.is_sunny ? ` Mostly sunny${after}.` : "";
  if (forecast.outlook === "dry" && isOnCard) {
    return `Dry, ${chanceOf(parts).replace("with ", "")}${atTheTop ? `,${atTheTop}` : "."}${sunny}`;
  }
  if (forecast.outlook === "dry") {
    return `Dry all the way, ${chanceOf(parts)}.${atTheTop}${sunny}`;
  }
  // Without this, missing warnings would look like safe conditions (QR18).
  const gaps = !forecast.has_gaps
    ? ""
    : beyond
      ? " The forecast doesn't reach to the end of the ride yet."
      : " Part of the forecast is missing.";
  const wet = parts.find((part) => part.rain);
  const rainy = wet ? `rain from around ${clock(wet.earliest)}, ${mostRain(parts)}` : "";
  if (forecast.outlook === "within") return `Within your limits: ${rainy}.${atTheTop}${sunny}`;
  if (forecast.outlook === "over") {
    const { over } = forecast;
    const coldest = worst(parts, (part) => (part.temperature === null ? null : -part.temperature));
    const windiest = worst(parts, (part) => part.gusts);
    const reasons = [
      over.includes("rain") && rainy,
      over.includes("cold") && `down to ${degrees(coldest!.temperature!)}`,
      over.includes("gusts") && `gusts up to ${Math.round(windiest!.gusts!)} km/h`,
    ].filter(Boolean);
    const also = rainy && !over.includes("rain") ? ` Also ${rainy}.` : "";
    return `Over your limit: ${reasons.join("; ")}.${also}${atTheTop}${gaps}`;
  }
  if (forecast.is_old) return `The forecast is old, so it may rain.${gaps}`;
  if (beyond) {
    return isKnown(parts)
      ? "The forecast doesn't reach to the end of the ride yet, so it may rain."
      : "No forecast is available yet.";
  }
  return isKnown(parts)
    ? "Part of the forecast is missing, so it may rain."
    : "The forecast isn't available right now, so it may rain.";
}
