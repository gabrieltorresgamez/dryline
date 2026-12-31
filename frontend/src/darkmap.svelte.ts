// swisstopo has no dark style, so its light one gets other colours in the browser (QR6).
import type { LayerSpecification, Map, StyleSpecification } from "maplibre-gl";
import { RIDE } from "./cardmap";

export const GROUND = "#212a31"; // A little lighter than `canvas`, so that shadows can be darker
const GREY = "rgba(80, 80, 80,"; // Like the heights on the map
const WATER = "#17364a";
const HALO: Hsl = [207, 0.22, 0.08]; // `canvas`

const theme = () => document.documentElement.dataset.theme ?? "light";
let wanted = $state(theme());
let isPossible = $state(true);
new MutationObserver(() => (wanted = theme())).observe(document.documentElement, {
  attributeFilter: ["data-theme"],
});

/** The rain and the shadows, with their legend, always have to suit the map below them (QR18). */
export const mapTheme = {
  get isDark() {
    return wanted.endsWith("dark") && isPossible;
  },
  /** The colours of the rides, which have to suit the map too. */
  get ride() {
    return RIDE[`${wanted.startsWith("hc") ? "hc-" : ""}${this.isDark ? "dark" : "light"}`];
  },
};

type Hsl = [hue: number, saturation: number, light: number];

function toHsl(r: number, g: number, b: number): Hsl {
  [r, g, b] = [r / 255, g / 255, b / 255];
  const [most, least] = [Math.max(r, g, b), Math.min(r, g, b)];
  const [range, light] = [most - least, (most + least) / 2];
  if (!range) return [0, 0, light];
  const hue =
    most === r ? ((g - b) / range) % 6 : most === g ? (b - r) / range + 2 : (r - g) / range + 4;
  return [(hue * 60 + 360) % 360, range / (1 - Math.abs(2 * light - 1)), light];
}

function toRgb([hue, saturation, light]: Hsl): number[] {
  const reach = saturation * Math.min(light, 1 - light);
  return [0, 8, 4].map((n) => {
    const k = (n + hue / 30) % 12;
    return Math.round(255 * (light - reach * Math.max(-1, Math.min(k - 3, 9 - k, 1))));
  });
}

/** Text and lines become light. Areas keep their order, so that slopes in the shade stay darker. */
function change(id: string, type: string, property: string): (from: Hsl) => Hsl {
  if (property.includes("halo")) return () => HALO;
  if (type === "symbol") return ([h, s, l]) => [h, s, Math.max(0.7, 1 - 0.7 * l)];
  if (type === "fill")
    return ([h, s, l]) =>
      s < 0.2 || id.startsWith("hillshade")
        ? [205, 0.19, Math.max(0.03, 0.16 - (0.99 - l) * 0.55)]
        : [h, s * 0.6, l * 0.32];
  if (/fill$/.test(id)) return ([h, s, l]) => [h, s * 0.35, l * 0.24]; // Roads
  if (/road_casing$/.test(id)) return ([h, s]) => [h, s * 0.3, 0.07];
  return ([h, s, l]) => [h, s * 0.6, 0.72 - 0.45 * l];
}

const NUMBERS = /^(rgb|hsl)a?\(([\d.]+),([\d.]+)(%?),([\d.]+)\4(?:,([\d.]+))?\)$/;

function recolour(value: unknown, to: (from: Hsl) => Hsl): unknown {
  if (Array.isArray(value)) return value.map((one) => recolour(one, to));
  if (value && typeof value === "object")
    return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, recolour(v, to)]));
  if (typeof value !== "string") return value;
  const [, kind, a, b, percent, c, alpha = 1] = NUMBERS.exec(value.replaceAll(" ", "")) ?? [];
  if (!kind || (kind === "hsl") !== !!percent) {
    // Other words are kinds of things on the map, such as "forest".
    if (/^(rgb|hsl|to-color)/.test(value) || CSS.supports("color", value))
      throw new Error(`unknown colour: ${value}`);
    return value;
  }
  const from: Hsl = percent ? [+a!, +b! / 100, +c! / 100] : toHsl(+a!, +b!, +c!);
  // Light names need all of their dark edge where much rain makes the map light.
  return `rgba(${toRgb(to(from)).join()},${to(from) === HALO && +alpha ? 1 : alpha})`;
}

/** The colours of a style, and those for the dark. null: it has some that nobody knows. */
export function darkColours(layers: LayerSpecification[]) {
  try {
    return layers.flatMap(({ id, type, paint }) =>
      // Without a colour, text is black.
      Object.entries({ ...(type === "symbol" && { "text-color": "rgb(0,0,0)" }), ...paint })
        .filter(([name]) => name.endsWith("-color"))
        .map(([name, light]) => {
          const plain = type === "background" ? GROUND : id === "water" ? WATER : null;
          return { id, name, light, dark: plain ?? recolour(light, change(id, type, name)) };
        }),
    );
  } catch {
    return null; // Half of the colours would be hard to read.
  }
}

/** Without railways, the red of stations, and borders of cantons, which distract from the route. */
export function calm(style: StyleSpecification): StyleSpecification {
  const layers = style.layers
    .filter(({ id }) => !id.includes("public_transport"))
    .map((layer) => {
      if (layer.type === "symbol") {
        // The names stay, because they help to find the way.
        const layout = JSON.stringify(layer.layout ?? {}).replace(/"(dot|square)_red"/g, '""');
        const paint = JSON.stringify(layer.paint ?? {}).replace(/rgba\(255, ?50, ?50,/g, GREY);
        return { ...layer, layout: JSON.parse(layout), paint: JSON.parse(paint) };
      }
      // Not with a filter: two kinds of them can't be mixed, and swisstopo uses both.
      const shown = /^boundary/.test(layer.id)
        ? ["match", ["get", "admin_level"], 2, 1, 0]
        : /^l\d_fill$/.test(layer.id) // Bridges
          ? ["match", ["get", "class"], ["rail", "transit"], 0, 1]
          : null;
      return shown && layer.type === "line"
        ? { ...layer, paint: { ...layer.paint, "line-opacity": shown } }
        : layer;
    });
  return { ...style, layers: layers as LayerSpecification[] };
}

/** For a map with this style, which can then change at any time. Nothing is loaded again. */
export function themed(style: StyleSpecification) {
  const colours = darkColours(style.layers);
  isPossible = !!colours;
  const before = new globalThis.Map<string, Uint8ClampedArray>();
  return {
    /** For the first picture, which would otherwise be white for a moment. */
    first(): StyleSpecification {
      if (!mapTheme.isDark) return style;
      const layers = style.layers.map((layer) => {
        const own = colours!.filter(({ id }) => id === layer.id);
        const dark = Object.fromEntries(own.map(({ name, dark }) => [name, dark]));
        return { ...layer, paint: { ...layer.paint, ...dark } } as LayerSpecification;
      });
      return { ...style, layers };
    },
    colours(map: Map, isDark: boolean) {
      for (const { id, name, light, dark } of colours ?? [])
        map.setPaintProperty(id, name as "line-color", (isDark ? dark : light) as string);
    },
    /** The small ones of swisstopo. They are there a little later than the colours. */
    signs(map: Map, isDark: boolean, own: string[]) {
      for (const id of map.listImages()) {
        const image = !own.includes(id) && map.getImage(id)?.data;
        if (!image || !image.data) continue;
        const { width, height } = image;
        if (!before.has(id)) before.set(id, new Uint8ClampedArray(image.data));
        const data = new Uint8ClampedArray(before.get(id)!);
        if (isDark)
          for (let i = 0; i < data.length; i += 4) {
            const [h, s, l] = toHsl(data[i]!, data[i + 1]!, data[i + 2]!);
            data.set(toRgb([h, s * 0.8, 1 - 0.7 * l]), i);
          }
        map.updateImage(id, { width, height, data });
      }
    },
  };
}

const FAINTEST = 0.35; // So that drizzle can be seen, also on the sunny side of a mountain

/** Turns the brightness of the rain round: more of it is lighter, or it would look dry (QR18). */
export const rainPaint = (isDark: boolean) => ({
  "raster-brightness-min": isDark ? 1 : 0,
  "raster-brightness-max": isDark ? FAINTEST : 1,
  "raster-hue-rotate": isDark ? 180 : 0, // It stays blue.
});

/** What `rainPaint` makes of a colour, for the legend. */
export function darkRain(colour: string): string {
  const rgb = [1, 3, 5].map((at) => parseInt(colour.slice(at, at + 2), 16));
  const add = 255 - (2 / 3) * rgb.reduce((a, b) => a + b);
  return `rgb(${rgb.map((one) => Math.round(255 * FAINTEST + (one + add) * (1 - FAINTEST))).join()})`;
}
