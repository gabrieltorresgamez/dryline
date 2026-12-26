export type Position = [lon: number, lat: number];

export interface Start {
  name: string;
  position: Position;
}

export interface Ride {
  start: Start;
  date: string;
  leave: string;
  back: string;
  maxRidingMinutes: number;
  /** null lets the app choose. */
  breakMinutes: number | null;
  /** Also loops over passes without a current status. */
  includeUnknown?: boolean;
}

/** The worst known values of one part of the ride. null is missing, never zero. */
export interface Part {
  from_metres: number;
  to_metres: number;
  earliest: string;
  latest: string;
  rain: number | null;
  rain_probability: number | null;
  temperature: number | null;
  gusts: number | null;
  thunderstorm: boolean | null;
  ice: boolean;
  strong_gusts: boolean;
  is_complete: boolean;
}

export interface Forecast {
  departure: string;
  back: string;
  outlook: "dry" | "unknown" | "wet";
  is_old: boolean;
  has_gaps: boolean;
  /** At least the end of the ride is too far ahead for a forecast. */
  is_beyond: boolean;
  fetched: string | null;
  top_height: number | null;
  top_temperature: number | null;
  parts: Part[];
}

export interface Loop {
  id: string;
  name: string;
  description: string;
  draft: boolean;
  metres: number;
  riding_seconds: number;
  break_seconds: number;
  passes: PassStatus[];
  /** Only nearby, at one place, or at certain hours, so they may not affect the ride. */
  possible_closures: { metres: number; updated: string; is_part_time: boolean }[];
  forecast: Forecast;
  line: Position[];
}

export interface PassStatus {
  name: string;
  status: "open" | "closed" | "unknown";
  /** A link, or the name of the traffic feed. */
  source: string | null;
  date: string | null;
}

export interface Suggestions {
  loops: Loop[];
  /** The shortest loop that takes too long, if none fits. */
  shortest: { name: string; riding_seconds: number; break_seconds: number } | null;
  /** Left out, with the closed passes, and when a closed road on it was reported. */
  closed: { name: string; passes: PassStatus[]; road_updated: string | null }[];
  /** Left out, because the status of these passes is unknown. */
  unknown: { name: string; passes: string[] }[];
  /** How many loops exist at all. */
  available: number;
  /** When the traffic feed last answered. null: never, or it is off. */
  closures_checked: string | null;
  /** Set by the page itself, which can stay open for hours. */
  closures_old?: boolean;
}

export class ApiError extends Error {}

export async function findLoops(ride: Ride): Promise<Suggestions> {
  const [lon, lat] = ride.start.position;
  let answer: Response;
  try {
    answer = await fetch("/api/suggestions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        start: { lon, lat },
        date: ride.date,
        leave: ride.leave,
        back: ride.back,
        max_riding_minutes: ride.maxRidingMinutes,
        break_minutes: ride.breakMinutes,
        include_unknown: ride.includeUnknown ?? false,
      }),
    });
  } catch {
    throw new ApiError("Dryline can't be reached. Check your connection and try again.");
  }
  if (answer.ok) return answer.json();
  const detail = await answer
    .json()
    .then((body) => body.detail)
    .catch(() => null);
  // Only our own messages are text. Anything else is a list of field errors.
  throw new ApiError(
    typeof detail === "string" ? detail : "Something went wrong. Check your entries and try again.",
  );
}

/** The notices of whoever runs this instance. Without an answer, there are no links. */
export async function hostNotices(): Promise<{ legal_url?: string; privacy_url?: string }> {
  try {
    const answer = await fetch("/api/host");
    return answer.ok ? await answer.json() : {};
  } catch {
    return {};
  }
}
