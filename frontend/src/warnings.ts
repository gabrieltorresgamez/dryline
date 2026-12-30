import type { Loop } from "./api";
import { kilometres, longDate } from "./format";
import { clock, dayAndClock, degrees, isOld, worst } from "./weather";

export type Level = "danger" | "caution";

/** Every warning in the app, the most urgent first (FR18). The chatbot has the same order. */
const LEVELS = {
  Closed: "danger",
  "Closed when you get there": "danger",
  "Closed on this day": "danger",
  "Closed near you": "danger",
  "Closed passes left out": "danger",
  "Closed passes included": "danger",
  "Closed road": "danger",
  "Thunderstorm possible": "danger",
  "Ice possible": "danger",
  "Strong gusts": "danger",
  "Google gets this route": "caution",
  "Google may choose other roads": "caution",
  // Many passes have no current status. If most rides were red, riders would stop noticing it.
  "Pass status unknown": "caution",
  "Not all roads are known": "caution",
  "Unknown passes included": "caution",
  "Unknown passes left out": "caution",
  "Your passes don't all fit": "caution",
  "No way to your passes": "caution",
  "Some of your passes left out": "caution",
  "Possible closure on the way": "caution",
  "High road with unknown status": "caution",
  "Wet roads possible": "caution",
  "Before sunrise": "caution",
  "After sunset": "caution",
  "Old forecast": "caution",
  "Incomplete forecast": "caution",
  "Fuel may not last": "caution",
  "Old list of closed roads": "caution",
  "No list of closed roads": "caution",
  "Close to your start": "caution",
} satisfies Record<string, Level>;

export type Title = keyof typeof LEVELS;

export interface Warning {
  title: Title;
  text: string;
}

export const levelOf = (title: Title): Level => LEVELS[title];

const ORDER = Object.keys(LEVELS);
export const byUrgency = (all: Warning[]) =>
  all.toSorted((a, b) => ORDER.indexOf(a.title) - ORDER.indexOf(b.title));

export const ABOUT_DATA: Title[] = ["Old forecast", "Incomplete forecast"];

/** Only the names, to compare rides. */
interface Brief {
  title: Title;
  name: string;
}

/** The first few for a card, and always whether the forecast can be trusted (QR18). */
export function onCard(loop: Loop, most: number): { shown: Brief[]; more: number } {
  const all = brief(loop);
  const data = all.filter(({ title }) => ABOUT_DATA.includes(title));
  const others = all.filter(({ title }) => !ABOUT_DATA.includes(title));
  return {
    shown: [...others.slice(0, most), ...data],
    more: Math.max(others.length - most, 0),
  };
}

const banned = (loop: Loop) => loop.passes.filter(({ ban }) => ban).map(({ name }) => name);

export function brief(loop: Loop): Brief[] {
  const passes = (status: string) =>
    loop.passes.filter((pass) => pass.status === status).map((pass) => pass.name);
  const unknown = passes("unknown");
  const name = (title: Title) => {
    if (title === "Pass status unknown")
      return unknown.length > 1
        ? `${unknown.length} unknown passes`
        : `Unknown pass: ${unknown[0]}`;
    if (title === "Closed") return `Closed: ${passes("closed").join(", ")}`;
    if (title === "Closed when you get there")
      return `Closed at that time: ${banned(loop).join(", ")}`;
    return title;
  };
  return warnings(loop).map(({ title }) => ({ title, name: name(title) }));
}

/**
 * One name for each thing to know, to find out what is new after a change. A time or a distance
 * that is only a bit different isn't new, but another pass or closure is.
 */
export function noted(loop: Loop): string[] {
  const passes = (status: string) =>
    loop.passes.filter((pass) => pass.status === status).map((pass) => pass.name);
  const numbered = (all: unknown[]) => all.map((_, i) => (i ? `number ${i + 1}` : ""));
  const several: Partial<Record<Title, string[]>> = {
    Closed: passes("closed"),
    "Closed when you get there": banned(loop),
    "Pass status unknown": passes("unknown"),
    "Possible closure on the way": numbered(loop.possible_closures),
    "High road with unknown status": numbered(loop.unknown_heights),
  };
  return warnings(loop).flatMap(({ title }) =>
    (several[title] ?? [""]).map((what) => (what ? `${title}, ${what}` : title)),
  );
}

/** Everything the rider has to know, and has to confirm before the export (FR18, FR22, QR19). */
export function warnings(loop: Loop): Warning[] {
  const { parts, has_gaps, fetched, wet, sunset, sunrise } = loop.forecast;
  const found: Warning[] = [];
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
  if (wet && wet.metres !== null) {
    found.push({
      title: "Wet roads possible",
      text: `From rain or snow before you get there, first ${wet.metres < 1000 ? "right at the start" : `around ${kilometres(wet.metres)} from the start`}, at ${clock(wet.earliest!)}.`,
    });
  }
  if (sunrise) {
    found.push({
      title: "Before sunrise",
      text: `The sun rises at ${clock(sunrise)}, and you leave at ${clock(loop.forecast.departure)}.`,
    });
  }
  if (sunset) {
    found.push({
      title: "After sunset",
      text: `The sun sets at ${clock(sunset)}. You may be on the road until ${clock(parts.at(-1)!.latest)}.`,
    });
  }
  // The page marks old forecasts only once a minute.
  if (fetched && isOld(loop.forecast)) {
    found.push({
      title: "Old forecast",
      text: `It is from ${dayAndClock(fetched)}. Search again to check for a newer one.`,
    });
  }
  if (has_gaps || wet?.metres === null) {
    found.push({
      title: "Incomplete forecast",
      text: "There can be rain, wet roads, ice, storms, or strong wind that isn't shown here.",
    });
  }
  if (loop.fuel?.gaps.length) {
    const where = loop.fuel.gaps.map(
      ({ from_metres, to_metres }) =>
        `from ${Math.round(from_metres / 1000)} to ${kilometres(to_metres)}`,
    );
    found.push({
      title: "Fuel may not last",
      text: `No fuel station that may be open is in reach with your reserve: ${where.join("; ")}. Look for one off your way before that.`,
    });
  }
  const closed = loop.passes.filter((pass) => pass.status === "closed");
  if (closed.length) {
    found.push({
      title: "Closed",
      text: `${closed.map((pass) => `${pass.name}, as of ${longDate(pass.date!)}`).join("; ")}. You can't ride there until ${closed.length > 1 ? "they open" : "it opens"}.`,
    });
  }
  const atThatTime = loop.passes.filter((pass) => pass.ban?.arrival);
  if (atThatTime.length) {
    found.push({
      title: "Closed when you get there",
      text: atThatTime
        .map(
          ({ name, ban }) =>
            `${name}: no motorcycles ${ban!.when}, as of ${longDate(ban!.date)}. You arrive around ${clock(ban!.arrival!)}.`,
        )
        .join(" "),
    });
  }
  if (loop.closed_road) {
    const { metres, updated } = loop.closed_road;
    found.push({
      title: "Closed road",
      text: `Around ${kilometres(metres)} from the start, reported by the Federal Roads Office. Last change: ${longDate(updated)}. You can't ride there until it opens.`,
    });
  }
  const unknown = loop.passes.filter((pass) => pass.status === "unknown").map((pass) => pass.name);
  if (unknown.length) {
    found.push({
      title: "Pass status unknown",
      text: `${unknown.join(", ")}. Check that the road is open before you leave.`,
    });
  }
  const high = loop.unknown_heights;
  if (high.length) {
    const places = high.map(
      ({ metres, height }) => `${Math.round(height)} m, ${kilometres(metres)} from the start`,
    );
    found.push({
      title: "High road with unknown status",
      text: `Dryline doesn't know whether the road is open here: ${places.join("; ")}. Check before you leave.`,
    });
  }
  const closures = loop.possible_closures;
  if (closures.length) {
    const places = [...new Set(closures.map((closure) => kilometres(closure.metres)))];
    const updated = closures
      .map((closure) => closure.updated)
      .sort()
      .at(-1)!;
    found.push({
      title: "Possible closure on the way",
      text: `The Federal Roads Office reports ${
        closures.length === 1 ? "a road" : `${closures.length} roads`
      } closed on or near your way, around ${places.join(", ")} from the start. Check before you leave. Last change: ${longDate(updated)}.`,
    });
  }
  return byUrgency(found);
}
