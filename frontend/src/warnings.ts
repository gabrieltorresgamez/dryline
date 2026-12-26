import type { Loop } from "./api";
import { kilometres, longDate } from "./format";
import { clock, dayAndClock, degrees, OLD_AFTER, worst } from "./weather";

export interface Warning {
  title: string;
  text: string;
}

/** Only the names, to compare rides. Never a colour alone (QR6). */
/** A card only has room for a few, so what can end a ride comes first. */
const URGENT = [
  "Closed",
  "Closed road",
  "Thunderstorm possible",
  "Ice possible",
  "Pass status unknown",
  "Possible closure on the way",
  "High road with unknown status",
];
const urgency = ({ title }: Warning) =>
  URGENT.includes(title) ? URGENT.indexOf(title) : URGENT.length;

const ABOUT_DATA = ["Old forecast", "Incomplete forecast"];

/** The first few for a card, and always whether the forecast can be trusted (QR18). */
export function onCard(loop: Loop, most: number): { shown: string[]; more: number } {
  const all = brief(loop);
  const data = all.filter((title) => ABOUT_DATA.includes(title));
  const others = all.filter((title) => !ABOUT_DATA.includes(title));
  return {
    shown: [...others.slice(0, most), ...data],
    more: Math.max(others.length - most, 0),
  };
}

export function brief(loop: Loop): string[] {
  const passes = (status: string) =>
    loop.passes.filter((pass) => pass.status === status).map((pass) => pass.name);
  const unknown = passes("unknown");
  const all = warnings(loop).sort((a, b) => urgency(a) - urgency(b));
  return all.map(({ title }) => {
    if (title === "Pass status unknown")
      return unknown.length > 1
        ? `${unknown.length} unknown passes`
        : `Unknown pass: ${unknown[0]}`;
    if (title === "Closed") return `Closed: ${passes("closed").join(", ")}`;
    return title;
  });
}

/** Everything the rider has to know, and has to confirm before the export (FR18, FR22, QR19). */
export function warnings(loop: Loop): Warning[] {
  const { parts, is_old, has_gaps, fetched, wet, sunset, sunrise } = loop.forecast;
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
  if (fetched && (is_old || Date.now() - Date.parse(fetched) > OLD_AFTER)) {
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
      text: `${closed.map((pass) => `${pass.name}, as of ${longDate(pass.date!)}`).join("; ")}. Your stops leave no way around it.`,
    });
  }
  if (loop.closed_road) {
    const { metres, updated } = loop.closed_road;
    found.push({
      title: "Closed road",
      text: `Around ${kilometres(metres)} from the start, reported by the Federal Roads Office. Last change: ${longDate(updated)}. Your stops leave no way around it.`,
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
  return found;
}
