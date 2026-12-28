import type { Loop } from "./api";
import { isOld, SOME_CHANCE } from "./weather";

export type Item = "coat" | "glove" | "layer" | "water" | "nothing" | "unknown";

const COLD = 10; // °C
const HOT = 28;

/** What to add to the full protective gear. It never says that something isn't needed (FR59). */
export function toTake({ forecast }: Loop): { item: Item; name: string }[] {
  const { parts, has_gaps, wet } = forecast;
  const isKnown = parts.every(
    (part) =>
      (part.rain ?? null) !== null && part.temperature !== null && part.rain_probability !== null,
  );
  if (!parts.length || !isKnown || has_gaps || wet?.metres === null || isOld(forecast))
    return [{ item: "unknown", name: "Forecast incomplete: pack for cold and rain" }];
  // Rounded, as they are shown. A thunderstorm brings rain, also if the amount says 0.
  const isCold = parts.some((part) => Math.round(part.temperature!) <= COLD);
  const isHot = parts.some((part) => Math.round(part.warmest ?? part.temperature!) >= HOT);
  const isWet = parts.some(
    (part) => part.rain || part.rain_probability! >= SOME_CHANCE || part.thunderstorm,
  );
  const found: { item: Item; name: string }[] = [];
  if (isWet) found.push({ item: "coat", name: "Rain gear" });
  if (isWet || isCold) {
    const kind = isWet ? (isCold ? "Warm, waterproof" : "Waterproof") : "Warm";
    found.push({ item: "glove", name: `${kind} gloves` });
  }
  if (isCold) found.push({ item: "layer", name: "Extra layer" });
  if (isHot) found.push({ item: "water", name: "Plenty of water" });
  if (!found.length) return [{ item: "nothing", name: "Nothing extra for this forecast" }];
  return found.slice(0, 3); // The cold and the rain come first.
}
