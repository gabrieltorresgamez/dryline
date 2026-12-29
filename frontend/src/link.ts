import { ApiError, type Position, type Roads } from "./api";

/** Everything that others see of a ride. It has no place for the rider's own start. */
export interface Shared {
  name: string;
  meeting: string;
  /** null: back to the meeting point. */
  end: string | null;
  date: string;
  time: string;
  breakMinutes: number | null;
  /** Made from a published loop, which has to be credited (C3). */
  isFromLoop: boolean;
  /** Without them, others would get other roads between the stops. */
  roads: Roads;
  /** Over a pass that is closed now. Without it, others would get a way around (FR21). */
  includeClosed?: boolean;
  /** From the meeting point to the end. */
  stops: Position[];
}

const VERSION = "2"; // 1 had no roads.
const CURVES: Roads["curviness"][] = ["direct", "some", "most"];
const MARK = "#ride=";
export const MAX_LINK = 4000; // Characters (FR45)
const MAX_NAME = 80;
const SCALE = 1e5; // About one metre

const DAMAGED =
  "This link is damaged, so the ride can't be shown. Copy the whole link, or ask for a new one.";

/** Finds typing and copying mistakes. It isn't meant to stop anyone from making a link (FNV-1a). */
export function checksum(text: string): string {
  let sum = 0x811c9dc5;
  for (const char of text) sum = Math.imul(sum ^ char.charCodeAt(0), 0x01000193) >>> 0;
  return sum.toString(36);
}

/** Letters that need no escaping in a link. */
export const toText = (bytes: Uint8Array) =>
  btoa(String.fromCharCode(...bytes))
    .replaceAll("+", "-")
    .replaceAll("/", "_")
    .replaceAll("=", "");

export const fromText = (text: string) =>
  Uint8Array.from(atob(text.replaceAll("-", "+").replaceAll("_", "/")), (char) =>
    char.charCodeAt(0),
  );

const shorten = (name: string) => [...name].slice(0, MAX_NAME).join("");

/** The ride is after the #, which browsers never send to the server (FR27). */
export function toLink(ride: Shared, page: string): string {
  const content = JSON.stringify([
    shorten(ride.name),
    shorten(ride.meeting),
    ride.end === null ? null : shorten(ride.end),
    ride.date,
    ride.time,
    ride.breakMinutes,
    ride.isFromLoop,
    [
      CURVES.indexOf(ride.roads.curviness),
      Number(ride.roads.motorways),
      Number(ride.roads.tolls),
      Number(ride.roads.unpaved),
    ],
    ride.stops.flat().map((value) => Math.round(value * SCALE)),
    ...(ride.includeClosed ? [ride.includeClosed] : []),
  ]);
  const text = toText(new TextEncoder().encode(content));
  return `${page}${MARK}${VERSION}.${text}.${checksum(VERSION + text)}`;
}

export const isRideLink = (hash: string) => hash.startsWith(MARK);

export function fromLink(hash: string): Shared {
  const [version = "", text = "", sum, ...rest] = hash.slice(MARK.length, MAX_LINK).split(".");
  if (/^\d+$/.test(version) && version !== VERSION) {
    throw new ApiError(
      "This link is from another version of Dryline. Ask for a new one, or open it where it was made.",
    );
  }
  let content: unknown;
  try {
    if (version !== VERSION || rest.length || sum !== checksum(version + text)) throw new Error();
    content = JSON.parse(new TextDecoder().decode(fromText(text)));
  } catch {
    throw new ApiError(DAMAGED);
  }
  if (!isValid(content)) throw new ApiError(DAMAGED);
  const [name, meeting, end, date, time, breakMinutes, isFromLoop, likes, numbers, includeClosed] =
    content;
  const [curves, motorways, tolls, unpaved] = likes;
  const roads: Roads = {
    curviness: CURVES[curves]!,
    motorways: Boolean(motorways),
    tolls: Boolean(tolls),
    unpaved: Boolean(unpaved),
  };
  const stops: Position[] = [];
  for (let i = 0; i < numbers.length; i += 2) {
    stops.push([numbers[i]! / SCALE, numbers[i + 1]! / SCALE]);
  }
  return { name, meeting, end, date, time, breakMinutes, isFromLoop, roads, stops, includeClosed };
}

/** JavaScript would turn 30 February into 2 March. */
function isDay(date: string): boolean {
  const day = new Date(`${date}T00:00Z`);
  return !Number.isNaN(day.getTime()) && day.toISOString().startsWith(date);
}

type Content = [
  string,
  string,
  string | null,
  string,
  string,
  number | null,
  boolean,
  [number, number, number, number],
  number[],
  true?,
];

/** Anyone can make a link, so nothing in it is trusted (QR14). */
function isValid(content: unknown): content is Content {
  if (!Array.isArray(content) || content.length < 9 || content.length > 10) return false;
  if (content.length === 10 && content[9] !== true) return false;
  const [name, meeting, end, date, time, breaks, isFromLoop, likes, numbers] = content as unknown[];
  const isName = (value: unknown) => typeof value === "string" && [...value].length <= MAX_NAME;
  return (
    isName(name) &&
    isName(meeting) &&
    meeting !== "" &&
    (end === null || isName(end)) &&
    typeof date === "string" &&
    /^\d{4}-\d\d-\d\d$/.test(date) &&
    isDay(date) &&
    typeof time === "string" &&
    /^([01]\d|2[0-3]):[0-5]\d$/.test(time) &&
    (breaks === null ||
      (Number.isInteger(breaks) && Number(breaks) >= 0 && Number(breaks) <= 1440)) &&
    typeof isFromLoop === "boolean" &&
    Array.isArray(likes) &&
    likes.length === 4 &&
    likes.every((value, i) => Number.isInteger(value) && value >= 0 && value <= (i ? 1 : 2)) &&
    Array.isArray(numbers) &&
    numbers.length >= 4 &&
    numbers.length <= 104 &&
    numbers.length % 2 === 0 &&
    numbers.every(
      (value, i) => Number.isInteger(value) && Math.abs(value) <= (i % 2 ? 90 : 180) * SCALE,
    )
  );
}
