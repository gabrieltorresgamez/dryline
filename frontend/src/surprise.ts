import type { Loop } from "./api";
import { levelOf, warnings } from "./warnings";

/** Only these can be a surprise: within the rider's limits, fully known, and without a danger (FR57). */
export const goodOnes = (loops: Loop[]) =>
  loops.filter(
    (loop) =>
      ["dry", "within"].includes(loop.forecast.outlook) &&
      !loop.forecast.has_gaps &&
      !warnings(loop).some(({ title }) => levelOf(title) === "danger"),
  );

/** A random one. None repeats until all were shown, and never twice in a row if there are others. */
export function surprise(loops: Loop[], shown: string[], random = Math.random): Loop | null {
  const good = goodOnes(loops);
  const round = shown.length % Math.max(good.length, 1);
  const before = round ? shown.slice(-round) : shown.slice(-1);
  const left = good.filter(({ id }) => !before.includes(id));
  return left[Math.floor(random() * left.length)] ?? good[0] ?? null;
}
