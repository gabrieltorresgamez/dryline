import type { LayerSpecification, Map, StyleSpecification } from "maplibre-gl";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { RIDE } from "./cardmap";
import { calm, darkColours, darkRain, GROUND, mapTheme, rainPaint, themed } from "./darkmap.svelte";
import recorded from "./lightbasemap.test.json"; // From swisstopo on 27 December 2026
import { DARKEST, HEIGHT, paint, UNKNOWN, WIDTH } from "./shadows";

const LAYERS = recorded.layers as unknown as LayerSpecification[];
/** As `RADAR_STEPS` on the server, from little to much. */
const RAIN = ["#a9c4e8", "#82a5d9", "#5d86c6", "#3e67ac", "#294887", "#1b2a5c"];
const RAIN_ALPHA = 0.75;

type Rgb = number[];
const hex = (colour: string): Rgb => [1, 3, 5].map((at) => parseInt(colour.slice(at, at + 2), 16));
const numbers = (colour: string): Rgb => colour.match(/[\d.]+/g)!.map(Number);
const over = (top: Rgb, below: Rgb, alpha = top[3] ?? 1): Rgb =>
  below.map((one, i) => top[i]! * alpha + one * (1 - alpha));

function light(colour: Rgb) {
  const [r, g, b] = colour.map((one) =>
    one <= 10 ? one / 255 / 12.92 : ((one / 255 + 0.055) / 1.055) ** 2.4,
  );
  return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!;
}
/** As in WCAG 2.2 */
function contrast(a: Rgb, b: Rgb) {
  const [less, more] = [light(a), light(b)].sort((x, y) => x - y);
  return (more! + 0.05) / (less! + 0.05);
}

/** Every colour inside a value, however deep. */
const inside = (value: unknown): string[] =>
  typeof value === "string"
    ? value.startsWith("rgba(")
      ? [value]
      : []
    : value && typeof value === "object"
      ? Object.values(value).flatMap(inside)
      : [];

const texts = (layers: LayerSpecification[]) =>
  darkColours(layers)!
    .filter(({ name }) => name === "text-color")
    .flatMap(({ dark }) => inside(dark));

beforeEach(() => {
  vi.stubGlobal("CSS", { supports: (_: string, value: string) => value === "white" }); // jsdom has none.
  document.documentElement.dataset.theme = "dark";
});
afterEach(() => vi.unstubAllGlobals());

test("QR6: on the dark map, all text has a contrast of 4.5 and the route one of 3", () => {
  const ground = hex(GROUND);
  expect(texts(LAYERS).length).toBeGreaterThan(20);
  for (const text of texts(LAYERS))
    expect(contrast(over(numbers(text), ground), ground), text).toBeGreaterThan(4.5);
  for (const { route } of [RIDE.dark, RIDE["hc-dark"]])
    expect(contrast(hex(route), ground)).toBeGreaterThan(4.5);
  // The areas below the text and the route are dark too.
  for (const { id, name, dark } of darkColours(LAYERS)!)
    if (name === "fill-color" && !id.startsWith("hachure"))
      for (const area of inside(dark)) expect(light(over(numbers(area), ground))).toBeLessThan(0.1);
});

test("QR6: on the roads of the dark map, the chosen ride has a contrast of 4 and the others one of 4.5", () => {
  const roads = darkColours(LAYERS)!
    .filter(({ id, name }) => /fill$/.test(id) && name === "line-color")
    .flatMap(({ dark }) => inside(dark).map(numbers))
    .filter(([, , , alpha]) => alpha === 1);
  expect(roads.length).toBeGreaterThan(10);
  for (const road of roads)
    for (const { route, other } of [RIDE.dark, RIDE["hc-dark"]]) {
      expect(contrast(hex(other), road), `${road}`).toBeGreaterThan(4.5);
      expect(contrast(hex(route), road), `${road}`).toBeGreaterThan(4);
    }
});

test("QR6: on the light map, the chosen ride has a contrast of 4.5, and the others one of 3", () => {
  // The ground, the most common roads, a lake, and a forest
  const below = ["#fcfcfc", "#ffffff", "#ffe6a0", "#ffe08a", "#c7e0f5", "#d7e0d1"].map(hex);
  for (const { route, other } of [RIDE.light, RIDE["hc-light"]])
    for (const one of below) {
      expect(contrast(hex(route), one), `${one}`).toBeGreaterThan(4.5);
      expect(contrast(hex(other), one), `${one}`).toBeGreaterThan(3);
    }
});

test("QR6, QR18, FR24: the ride or its edge has a contrast of 3 on any rain, which is blue too", () => {
  for (const [theme, { route, halo }] of Object.entries(RIDE)) {
    const isDark = theme.endsWith("dark");
    const ground = hex(isDark ? GROUND : "#fcfcfc");
    expect(contrast(hex(route), hex(halo)), theme).toBeGreaterThan(3);
    for (const colour of RAIN) {
      const rain = over(isDark ? numbers(darkRain(colour)) : hex(colour), ground, RAIN_ALPHA);
      const best = Math.max(contrast(hex(route), rain), contrast(hex(halo), rain));
      expect(best, `${theme}, ${colour}`).toBeGreaterThan(3);
    }
  }
});

test("QR6: the dark map stays readable if swisstopo renames its layers or leaves a colour out", () => {
  const renamed = LAYERS.map((layer, i) => ({ ...layer, id: `new-${i}` })) as LayerSpecification[];
  const plain = { id: "plain", type: "symbol", source: "x" } as LayerSpecification; // Black text
  const ground = hex(GROUND);
  expect(darkColours(renamed)![0]!.dark).toBe(GROUND);
  expect(texts([...renamed, plain]).length).toBe(texts(LAYERS).length + 1);
  for (const text of texts([...renamed, plain]))
    expect(contrast(over(numbers(text), ground), ground), text).toBeGreaterThan(4.5);
});

const style = (layers: LayerSpecification[]): StyleSpecification => ({
  version: 8,
  sources: {},
  layers,
});

/** A map that only remembers its colours. */
function fakeMap() {
  const painted: Record<string, unknown> = {};
  const map = {
    setPaintProperty: (id: string, name: string, value: unknown) =>
      (painted[`${id} ${name}`] = value),
  };
  return { painted, map: map as unknown as Map };
}

test("FR24: the map has no railways and no borders between cantons, but the one of the country", () => {
  const left = calm(style(LAYERS)).layers;
  const gone = LAYERS.filter(({ id }) => !left.some((one) => one.id === id)).map(({ id }) => id);
  expect(gone).toEqual([
    "tunnel_public_transport",
    "public_transport",
    "l1_public_transport",
    "l2_public_transport_aerialway",
  ]);
  const changed = left.filter((one) => one.type === "line" && !LAYERS.includes(one));
  const national = ["match", ["get", "admin_level"], 2, 1, 0];
  const noRailway = ["match", ["get", "class"], ["rail", "transit"], 0, 1];
  expect(
    changed.map(({ id, paint }) => [id, (paint as Record<string, unknown>)["line-opacity"]]),
  ).toEqual([
    ["boundary_disputed", national],
    ["boundary", national],
    ["l1_fill", noRailway],
    ["l2_fill", noRailway],
  ]);
});

test("FR24: the map has no red signs of stations, but still their names and all other signs", () => {
  const signs = (layers: LayerSpecification[]) =>
    layers.flatMap(({ id, layout }) =>
      id.startsWith("poi_") ? [layout as Record<string, unknown>] : [],
    );
  const before = signs(LAYERS);
  const after = signs(calm(style(LAYERS)).layers);
  expect(JSON.stringify(before)).toMatch(/"dot_red".*"square_red"/);
  expect(JSON.stringify(after)).not.toContain("red");
  for (const sign of ["camping_grey", "hospital_grey", "castle_grey", "dot_blue"])
    expect(JSON.stringify(after)).toContain(sign);
  expect(after.map((one) => one["text-field"])).toEqual(before.map((one) => one["text-field"]));
  const red = /255, 50, 50/;
  expect(JSON.stringify(LAYERS)).toMatch(red);
  expect(JSON.stringify(calm(style(LAYERS)))).not.toMatch(red); // The names are grey (#126).
});

test("QR6: the first picture has the colours of the theme already", async () => {
  const theme = themed(style(LAYERS));
  const { map, painted } = fakeMap();
  theme.colours(map, true);
  for (const { id, paint } of theme.first().layers)
    for (const [name, value] of Object.entries(paint ?? {}))
      expect(painted[`${id} ${name}`]).toEqual(value);
  document.documentElement.dataset.theme = "light";
  await vi.waitFor(() => expect(mapTheme.isDark).toBe(false));
  expect(theme.first().layers).toBe(LAYERS);
  document.documentElement.dataset.theme = "dark";
  await vi.waitFor(() => expect(mapTheme.isDark).toBe(true));
});

test("QR6: the light map gets its own colours back", () => {
  const { map, painted } = fakeMap();
  const theme = themed(style(LAYERS));
  theme.colours(map, true);
  expect(painted["background background-color"]).toBe(GROUND);
  theme.colours(map, false);
  for (const { id, paint } of LAYERS)
    for (const [name, value] of Object.entries(paint ?? {}))
      expect(painted[`${id} ${name}`]).toEqual(value);
});

test.each([
  ["white"],
  ["rgb(1 2 3)"],
  ["hsl(20deg, 10%, 5%)"],
  [["match", ["get", "class"], "forest", "white", "rgb(1,2,3)"]],
  [["rgb", 1, 2, 3]],
])("QR6, QR18: with a colour that nobody knows, all of the map stays light: %j", (colour) => {
  const added = { id: "x", type: "line", source: "x", paint: { "line-color": colour } };
  const { map, painted } = fakeMap();
  const all = style([...LAYERS, added as LayerSpecification]);
  const theme = themed(all);
  theme.colours(map, true);
  expect(theme.first()).toBe(all);
  expect(painted).toEqual({});
  expect(mapTheme.isDark).toBe(false); // Also for the rain, the shadows, and the legend
  themed(style(LAYERS));
  expect(mapTheme.isDark).toBe(true);
});

test("the map follows the theme of the page", async () => {
  for (const [name, isDark] of [
    ["light", false],
    ["hc-dark", true],
    ["hc-light", false],
    ["dark", true],
  ] as const) {
    document.documentElement.dataset.theme = name;
    await vi.waitFor(() => expect(mapTheme.isDark).toBe(isDark));
  }
});

/** What MapLibre's shader for pictures does: first it turns the hue, then it sets the brightness. */
function shown(colour: Rgb): Rgb {
  const { "raster-brightness-min": min, "raster-brightness-max": max } = rainPaint(true);
  const turn = (rainPaint(true)["raster-hue-rotate"] * Math.PI) / 180;
  const [sin, cos] = [Math.sin(turn), Math.cos(turn)];
  const [a, b, c] = [
    (2 * cos + 1) / 3,
    (-Math.sqrt(3) * sin - cos + 1) / 3,
    (Math.sqrt(3) * sin - cos + 1) / 3,
  ];
  const [red, green, blue] = colour as [number, number, number];
  return [
    red * a + green * b + blue * c,
    red * c + green * a + blue * b,
    red * b + green * c + blue * a,
  ].map((one) => (min + (max - min) * (one / 255)) * 255);
}

test("QR18: the legend has the colours of the rain on the dark map", () => {
  for (const colour of RAIN)
    numbers(darkRain(colour)).forEach((one, i) =>
      expect(one).toBeCloseTo(shown(hex(colour))[i]!, -0.5),
    );
});

test("QR18: on the dark map, more rain is always lighter, also where the sun is painted", () => {
  const ground = hex(GROUND);
  const cells = new Int32Array(WIDTH * HEIGHT);
  const sunny = over([...paint(new Uint8Array(1), cells, true).slice(0, 3)], ground, 56 / 255);
  for (const below of [ground, sunny]) {
    const steps = RAIN.map((colour) => over(numbers(darkRain(colour)), below, RAIN_ALPHA));
    let before = below;
    for (const step of steps) {
      expect(light(step)).toBeGreaterThan(light(before));
      before = step;
    }
    // The least rain can be seen at least as well as on the light map.
    expect(contrast(steps[0]!, below)).toBeGreaterThan(1.4);
  }
});

test("FR53, QR18: on the dark map, the sun is light, and unknown is hatched and never like it", () => {
  const ground = hex(GROUND);
  const cells = new Int32Array(WIDTH * HEIGHT);
  const row = (value: number) => {
    const picture = paint(new Uint8Array([value]), cells, true);
    return Array.from({ length: 12 }, (_, x) => {
      const [r, g, b, alpha] = picture.slice(x * 4, x * 4 + 4);
      return light(over([r!, g!, b!], ground, alpha! / 255));
    });
  };
  const [sun, half, shadow] = [row(0), row(DARKEST / 2), row(DARKEST)];
  expect(new Set(shadow)).toEqual(new Set([light(ground)]));
  expect(new Set(sun).size).toBe(1);
  expect(half[0]).toBeGreaterThan(shadow[0]!);
  expect(sun[0]).toBeGreaterThan(half[0]!);
  const unknown = row(UNKNOWN);
  expect(new Set(unknown).size).toBe(2);
  // Zoomed in, no line may be in view.
  for (const one of unknown) expect(Math.abs(one - sun[0]!)).toBeGreaterThan(0.03);
  expect(unknown.filter((one) => one < light(ground))).toHaveLength(10);
  const [red, green, blue] = paint(new Uint8Array([UNKNOWN]), cells, true);
  expect([green, blue]).toEqual([red, red]); // The lines are grey, not warm as the sun.
  // Farther out than the heights go
  const outside = paint(new Uint8Array(1), cells.fill(-1), true);
  const hatched = paint(new Uint8Array([UNKNOWN]), cells.fill(0), true);
  // `toEqual` needs seconds for a whole picture.
  expect(Buffer.from(outside.buffer).equals(Buffer.from(hatched.buffer))).toBe(true);
});
