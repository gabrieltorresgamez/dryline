import type { Position, Start } from "./api";

const API = "https://api3.geo.admin.ch/rest/services";
export const MAP_STYLE =
  "https://vectortiles.geo.admin.ch/styles/ch.swisstopo.lightbasemap.vt/style.json";

const MAX_PLACES = 6;
/** Municipalities. Their point is the middle of the whole area, for Chur high above the town. */
const AREA = "gg25";

export async function searchPlaces(text: string, signal: AbortSignal): Promise<Start[]> {
  const query = new URLSearchParams({
    type: "locations",
    origins: "zipcode,gg25,gazetteer,address",
    sr: "4326",
    limit: "50",
    searchText: text,
  });
  const answer = await fetch(`${API}/api/SearchServer?${query}`, { signal });
  if (!answer.ok) throw new Error(`search failed: ${answer.status}`);
  const { results } = await answer.json();
  const places = new Map<string, Start>();
  const areas: Start[] = [];
  for (const { attrs } of results as { attrs: Attributes }[]) {
    const name = plainText(attrs.label);
    const place: Start = { name, position: [attrs.lon, attrs.lat] };
    if (attrs.origin === AREA) areas.push(place);
    else if (isUseful(attrs) && !places.has(name)) places.set(name, place);
  }
  const towns = new Set([...places.keys()].map((name) => name.split(" - ")[0]));
  for (const { name, position } of areas) {
    if (!towns.has(name)) {
      const full = `${name}, middle of the area`;
      places.set(full, { name: full, position });
    }
  }
  return [...places.values()].slice(0, MAX_PLACES);
}

interface Attributes {
  label: string;
  lon: number;
  lat: number;
  origin: string;
  objectclass?: string;
}

/** The name directory is full of schools, tunnels, and exits. Only places and passes help here. */
function isUseful({ origin, objectclass, label }: Attributes): boolean {
  if (origin !== "gazetteer" || objectclass === "TLM_SIEDLUNGSNAME") return true;
  return objectclass === "TLM_NAME_PKT" && /pass<\/i>/i.test(label);
}

/** Makes "Sattelegg (SZ) - Einsiedeln" from "<i>Ort</i> <b>Sattelegg</b> (SZ) - Einsiedeln". */
export function plainText(html: string): string {
  const { body } = new DOMParser().parseFromString(
    html.replace(/^([^<]+) <b>/, "$1, <b>"), // The street and the town.
    "text/html",
  );
  for (const kind of body.querySelectorAll("i")) kind.remove();
  const text = body.textContent.replace(" #,", ",").replace(/\s+/g, " ").trim();
  // Zürich is followed by a list of all communities around it.
  return text.replace(/ - [^,]+,.*$/, "");
}

export interface Height {
  /** Metres from the start. */
  distance: number;
  height: number;
}

const MAX_CORNERS = 4900; // The service refuses more than 5,000.

export async function heightProfile(line: Position[], signal: AbortSignal): Promise<Height[]> {
  const step = Math.max(1, Math.ceil(line.length / MAX_CORNERS));
  const corners = line.filter((_, i) => i % step === 0 || i === line.length - 1);
  const answer = await fetch(`${API}/profile.json`, {
    method: "POST",
    signal,
    // The service refuses the charset that browsers add on their own.
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      geom: JSON.stringify({ type: "LineString", coordinates: corners.map(toSwissGrid) }),
      sr: "2056",
      nb_points: "1000",
    }).toString(),
  });
  if (!answer.ok) throw new Error(`profile failed: ${answer.status}`);
  const points: { dist: number; alts: { COMB?: number } }[] = await answer.json();
  const heights = points.flatMap(({ dist, alts }) =>
    typeof alts.COMB === "number" ? [{ distance: dist, height: alts.COMB }] : [],
  );
  if (heights.length < 2) throw new Error("profile is empty");
  return heights;
}

/** WGS84 to the Swiss grid LV95, with the approximation swisstopo publishes (about 1 m). */
export function toSwissGrid([lon, lat]: Position): [east: number, north: number] {
  const p = (lat * 3600 - 169028.66) / 10000;
  const l = (lon * 3600 - 26782.5) / 10000;
  return [
    2600072.37 + 211455.93 * l - 10938.51 * l * p - 0.36 * l * p * p - 44.54 * l ** 3,
    1200147.07 +
      308807.95 * p +
      3745.25 * l * l +
      76.63 * p * p -
      194.56 * l * l * p +
      119.79 * p ** 3,
  ];
}
