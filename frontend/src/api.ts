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
}

export interface Loop {
  id: string;
  name: string;
  description: string;
  draft: boolean;
  metres: number;
  riding_seconds: number;
  break_seconds: number;
  passes: { name: string; status: "open" | "closed" | "unknown" }[];
  line: Position[];
}

export interface Suggestions {
  loops: Loop[];
  /** The shortest loop that takes too long, if none fits. */
  shortest: { name: string; riding_seconds: number; break_seconds: number } | null;
  closed: string[];
  /** How many loops exist at all. */
  available: number;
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
