import type { Loop } from "./api";
import { ABOUT_DATA, levelOf, warnings } from "./warnings";

/** Only these can be a surprise: within the rider's limits, fully known, and without a danger (FR57). */
const goodOnes = (loops: Loop[]) =>
  loops.filter(
    (loop) =>
      ["dry", "within"].includes(loop.forecast.outlook) &&
      !warnings(loop).some(
        ({ title }) => levelOf(title) === "danger" || ABOUT_DATA.includes(title),
      ),
  );

/** A random one of those shown least, and never twice in a row if there are others. */
export function surprise(loops: Loop[], shown: string[], random = Math.random): Loop | null {
  const good = goodOnes(loops);
  const others = good.filter(({ id }) => id !== shown.at(-1));
  const pool = others.length ? others : good;
  const times = ({ id }: Loop) => shown.filter((one) => one === id).length;
  const least = Math.min(...pool.map(times));
  const left = pool.filter((loop) => times(loop) === least);
  return left[Math.floor(random() * left.length)] ?? null;
}
