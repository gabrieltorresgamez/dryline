import { ApiError } from "./api";
import { checksum, fromText, toText } from "./link";
import list from "./passes.json";

export interface Pass {
  id: string;
  name: string;
  lon: number;
  lat: number;
}

/**
 * A stamp in a link is a place in this list. So passes are only ever added at its end, and none is
 * removed, not even if Dryline drops it (FR58).
 */
export const PASSES = (list as [string, string, number, number][]).map(
  ([id, name, lon, lat]): Pass => ({ id, name, lon, lat }),
);

/** As a person reads it. */
export const byName = PASSES.toSorted((a, b) => a.name.localeCompare(b.name, "de"));

/** As many as the server takes for one ride (FR62). */
export const MOST_CHOSEN = 12;

export const namesOf = (ids: string[]) =>
  ids.map((id) => PASSES.find((one) => one.id === id)!.name);

const VERSION = "1";
const MARK = "#passes=";
const MOST = 200; // Characters. Far more than for all passes

const DAMAGED =
  "This passport link is damaged, so nothing was added. Copy the whole link, and open it again.";

const plain = (text: string) =>
  text
    .normalize("NFD")
    .replace(/\p{Mn}/gu, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, " ")
    .trim();

/** Also without the accents, and with "ae" for "ä", as in the ids. */
export function search(passes: Pass[], text: string): Pass[] {
  const wanted = plain(text);
  return passes.filter((one) => [one.name, one.id].some((name) => plain(name).includes(wanted)));
}

/** The first few, so that "Ricken" comes before "Oberricken". */
export function suggest(passes: Pass[], text: string): Pass[] {
  const isFirst = ({ name }: Pass) => plain(name).startsWith(plain(text));
  return search(passes, text)
    .toSorted((a, b) => Number(isFirst(b)) - Number(isFirst(a)))
    .slice(0, 6);
}

/** All stamps are after the #, which browsers never send to the server. */
export function toPassportLink(stamps: string[], page: string): string {
  const bytes = new Uint8Array(Math.ceil(PASSES.length / 8));
  PASSES.forEach(({ id }, i) => {
    if (stamps.includes(id)) bytes[i >> 3]! |= 1 << (i & 7);
  });
  const text = toText(bytes);
  return `${page}${MARK}${VERSION}.${text}.${checksum(VERSION + text)}`;
}

export const isPassportLink = (hash: string) => hash.startsWith(MARK);

/** The ids of its passes. Anyone can make a link, so nothing in it is trusted (QR14). */
export function fromPassportLink(hash: string): string[] {
  const [version = "", text = "", sum, ...rest] = hash.slice(MARK.length).split(".");
  const isWhole = hash.length <= MOST && !rest.length && sum === checksum(version + text);
  if (!isWhole || !/^\d+$/.test(version)) throw new ApiError(DAMAGED);
  let bytes: Uint8Array;
  try {
    bytes = fromText(text);
  } catch {
    throw new ApiError(DAMAGED);
  }
  const places = [...bytes].flatMap((byte, i) =>
    Array.from({ length: 8 }, (_, bit) => (byte & (1 << bit) ? i * 8 + bit : -1)),
  );
  const ridden = places.filter((place) => place >= 0);
  if (version !== VERSION || ridden.some((place) => place >= PASSES.length)) {
    throw new ApiError(
      "This passport link is from a newer version of Dryline, so nothing was added. Reload the page, and open the link again.",
    );
  }
  if (!ridden.length) throw new ApiError(DAMAGED);
  return ridden.map((place) => PASSES[place]!.id);
}
