import { fireEvent, render, screen, within } from "@testing-library/svelte";
import { tick } from "svelte";
import { beforeEach, expect, test, vi } from "vitest";
import type { Loop } from "./api";
import { RIDE as COLOURS } from "./cardmap";
import { mapTheme } from "./darkmap.svelte";
import { type Pass, PASSES } from "./passport";
import RideMap from "./RideMap.svelte";

// jsdom has no WebGL, so this map only keeps what it is told.
const { shown, calls, placed, offered, layers, plays } = vi.hoisted(() => ({
  layers: {} as Record<string, unknown>,
  plays: [] as unknown[],
  calls: {} as Record<string, (event: unknown) => void>,
  placed: [] as unknown[],
  offered: { id: "" as unknown, text: "" },
  shown: {} as Record<string, { features: { properties: { sign?: string } }[] }>,
}));

const updates: string[] = [];
/** How the map was told to move to a ride. */
const fits: object[] = [];
const jumps: object[] = [];
/** The sides on which boxes touch their places. */
const sides: unknown[] = [];
const painted: Record<string, unknown> = {};
const below: Record<string, string> = {};
const signs: Record<string, unknown> = {};
const filters: Record<string, unknown> = {};
let zoom = 8;
/** How far the rider has turned the map, in radians. */
let turned = 0;
/** Below 1, the rider has zoomed out. */
let scale = 1;
/** Until the lines are ready to be drawn. */
let drawing = Promise.resolve();
vi.mock("maplibre-gl", () => {
  class Map {
    touchZoomRotate = { disableRotation: () => {} };
    on(name: string, call: () => void) {
      calls[name] = call;
      if (name === "load") setTimeout(call);
    }
    project([lon, lat]: [number, number]) {
      const [x, y] = [lon * 1000 * scale, -lat * 1000 * scale];
      const [cos, sin] = [Math.cos(turned), Math.sin(turned)];
      return { x: x * cos - y * sin, y: x * sin + y * cos };
    }
    sources: Record<string, unknown> = {};
    addSource(id: string, source: { canvas?: unknown }) {
      this.sources[id] = source.canvas;
    }
    removeSource(id: string) {
      delete this.sources[id];
    }
    removeLayer(id: string) {
      delete layers[id];
    }
    constructor({ transformStyle }: { transformStyle: (...all: unknown[]) => unknown }) {
      calls.style = (style) => transformStyle(undefined, style) as never;
      calls.style(this.getStyle());
    }
    once(name: string, call: () => void) {
      calls[name] = call;
    }
    getStyle() {
      const paint = { "text-color": "rgb(1, 2, 3)" };
      return { layers: [{ id: "names", type: "symbol", paint }] };
    }
    getSource(id: string) {
      return {
        play: () => plays.push(this.sources[id]),
        pause() {},
        updateImage: ({ url }: { url: string }) => updates.push(url),
        setData: (data: (typeof shown)[string]) => {
          shown[id] = data;
          return drawing;
        },
      };
    }
    addControl() {}
    getZoom = () => zoom;
    off() {}
    addLayer({ id, source }: { id: string; source: string }) {
      layers[id] = this.sources[source];
    }
    addImage() {}
    setFilter(layer: string, filter: unknown[]) {
      filters[layer] = filter[2];
      // The line and its light edge belong together.
      offered.id = filters.offered === filters["offered-outline"] ? filters.offered : "differs";
    }
    canvas?: HTMLCanvasElement;
    getCanvas() {
      if (!this.canvas) {
        this.canvas = document.createElement("canvas");
        this.canvas.tabIndex = 0;
        document.querySelector(".canvas")!.append(this.canvas);
      }
      return this.canvas;
    }
    setMaxZoom() {}
    setPaintProperty(id: string, name: string, value: unknown) {
      painted[`${id} ${name}`] = value;
    }
    moveLayer(id: string, before: string) {
      below[id] = before;
    }
    listImages() {
      return ["fuel", "tree"];
    }
    getImage() {
      return { data: { width: 1, height: 1, data: new Uint8Array([10, 10, 10, 255]) } };
    }
    updateImage(id: string, image?: { data: Uint8ClampedArray }) {
      signs[id] = image?.data[0]; // jsdom can't draw our own.
    }
    resize() {}
    remove() {}
    fitBounds(_: unknown, options: object) {
      fits.push(options);
    }
    unproject([x, y]: [number, number]) {
      const [cos, sin] = [Math.cos(turned), Math.sin(turned)];
      return { lng: (x * cos + y * sin) / 1000, lat: (x * sin - y * cos) / 1000 };
    }
    getBounds() {}
    jumpTo(options: object) {
      jumps.push(options);
    }
    queryRenderedFeatures() {
      return [];
    }
  }
  class Other {}
  class Popup {
    constructor({ anchor }: { anchor?: string }) {
      sides.push(anchor);
    }
    setLngLat = () => this;
    addTo = () => this;
    content?: HTMLElement;
    getElement = () => this.content;
    isOpen = () => !!this.content?.isConnected;
    setDOMContent = (content: HTMLElement) => {
      this.content = content;
      document.body.append(content);
      return this;
    };
    remove = () => {
      offered.text = "";
      this.content?.remove();
    };
    setText = (text: string) => {
      offered.text = text;
      return this;
    };
  }
  class Marker {
    constructor(private options?: { element?: HTMLElement }) {}
    setLngLat(place: unknown) {
      placed.push(place);
      return this;
    }
    addTo() {
      const { element } = this.options ?? {};
      if (element) document.querySelector(".canvas")!.append(element);
      return this;
    }
    remove() {
      this.options?.element?.remove();
      placed.push(null);
    }
  }
  return {
    Map,
    Marker,
    Popup,
    NavigationControl: Other,
    AttributionControl: Other,
    setWorkerUrl: () => {},
  };
});

const place = { lon: 8.6, lat: 47, metres: 1000, name: "Avia", opening_hours: null, is_open: null };
const RIDE = {
  name: "Klausen",
  line: [
    [8.5, 47],
    [8.7, 47.1],
  ],
  places: [
    { ...place, kind: "fuel" },
    { ...place, kind: "picnic_site" },
  ],
  fuel: { stops: [0], gaps: [] },
} as unknown as Loop;

beforeEach(() => {
  turned = 0;
  window.matchMedia = () => ({ matches: false }) as MediaQueryList;
  HTMLCanvasElement.prototype.getContext = (() =>
    new Proxy({}, { get: () => () => {}, set: () => true })) as never;
});

const show = (hasPlaces: boolean) =>
  render(RideMap, { start: null, loops: [RIDE], selected: RIDE, hasPlaces, onpick: () => true });

test("FR8: the map shows fuel stations and rest stops only if they are wanted", async () => {
  const { rerender } = show(false);
  // Says what the signs say, because a keyboard can't open them (QR6).
  const list = () => screen.queryByRole("region", { name: "Fuel stations and rest stops" });
  const listed = () =>
    within(list()!)
      .getAllByRole("listitem")
      .map((one) => one.textContent);
  await vi.waitFor(() => expect(shown.route?.features).toHaveLength(1));
  expect(shown.places!.features).toEqual([]);
  expect(list()).toBeNull();
  await rerender({ hasPlaces: true });
  expect(shown.places!.features.map((one) => one.properties.sign)).toEqual(["fill", "rest"]);
  const avia = "Avia. Fuel station. After 1 km. Opening hours unknown";
  expect(listed()).toEqual([avia, "Avia. Picnic site. After 1 km"]);
  expect(list()!.tabIndex).toBe(0); // To scroll it
  await rerender({ onlyFill: true }); // In the simple view (FR52)
  expect(shown.places!.features.map((one) => one.properties.sign)).toEqual(["fill"]);
  expect(listed()).toEqual([avia]);
});

const FURKA = {
  name: "Furka",
  status: "closed" as const,
  source: "https://www.ur.ch/",
  date: "2026-12-26",
  expires: null,
  lon: 8.415,
  lat: 46.5726,
};

test("FR21, QR6: a sign for each closed pass says since when and who says so", async () => {
  const picked = vi.fn(() => false);
  zoom = 8;
  const { rerender } = render(RideMap, {
    ...{ start: null, loops: [RIDE], selected: RIDE, onpick: picked },
    closed: [FURKA, { ...FURKA, name: "Susten", lon: 8.4466, source: "A tourist office" }],
  });
  const sign = await screen.findByRole("button", {
    name: "Furka closed, as of 26 December 2026",
  });
  expect(screen.queryByText(/can be closed too/)).toBeNull(); // Nothing below the map (#240)
  expect(sign.parentElement!.classList).not.toContain("near"); // Then it also shows the names.
  sign.focus();
  await fireEvent.click(sign);
  expect(picked).toHaveBeenLastCalledWith([8.415, 46.5726]);
  const source = screen.getByRole("link", { name: "Source for Furka" });
  expect(source.getAttribute("href")).toBe("https://www.ur.ch/");
  expect(source.parentElement!.textContent).toMatch(/^Furka is closed, as of 26 December 2026\./);
  const others = screen.getByText("Passes without a sign can be closed too.");
  expect(source.getAttribute("aria-describedby")).toBe(others.id);

  await rerender({
    closed: [FURKA, { ...FURKA, name: "Susten", lon: 8.4466, source: "A tourist office" }],
  });
  expect(sign.isConnected).toBe(true); // The next answer has the same ones.
  source.focus();
  await fireEvent.keyDown(source, { key: "Escape" });
  expect(document.activeElement).toBe(sign);
  expect(screen.queryByRole("link", { name: /Furka/ })).toBeNull();

  await fireEvent.click(screen.getByRole("button", { name: /^Susten/ }));
  expect(screen.queryByRole("link", { name: /Source/ })).toBeNull();
  picked.mockReturnValue(true); // The rider sets the start there.
  await fireEvent.click(sign);
  expect(screen.queryByRole("link", { name: /Source/ })).toBeNull();

  await rerender({ closed: [] });
  expect(screen.queryByRole("button", { name: /closed/ })).toBeNull();
});

test("FR21, QR6: the box of a closed pass opens where there is room, and stays there", async () => {
  // Without a side, MapLibre chooses again once the map comes to rest, and the box can jump.
  vi.spyOn(Element.prototype, "clientWidth", "get").mockReturnValue(900);
  vi.spyOn(Element.prototype, "clientHeight", "get").mockReturnValue(600);
  sides.length = 0;
  const at = { "top-left": [100, 100], bottom: [450, 500], "bottom-right": [800, 500] };
  const closed = Object.entries(at).map(([name, [x, y]]) => ({
    ...FURKA,
    ...{ name, lon: x! / 1000, lat: -y! / 1000 },
  }));
  render(RideMap, { start: null, loops: [RIDE], selected: RIDE, onpick: () => false, closed });
  for (const name of Object.keys(at))
    await fireEvent.click(
      await screen.findByRole("button", { name: new RegExp(`^${name} closed`) }),
    );
  vi.restoreAllMocks();
  expect(sides).toEqual(Object.keys(at));
});

test("FR61: the sign of a pass with a ban says when, also if it is closed for everyone", async () => {
  const ban = {
    when: "on Sundays",
    source: "https://so.ch/",
    date: "2026-12-29",
    arrival: null,
    next_day: null,
  };
  const only = { ...FURKA, status: "unknown" as const, source: null, date: null, ban };
  const closed = [
    { ...only, name: "Weissenstein" },
    { ...FURKA, ban },
  ];
  render(RideMap, { start: null, loops: [], selected: null, onpick: () => false, closed });
  const when = "closed to motorcycles on Sundays, as of 29 December 2026";
  await fireEvent.click(await screen.findByRole("button", { name: `Weissenstein ${when}` }));
  const source = screen.getByRole("link", { name: "Source for Weissenstein" });
  expect(source.getAttribute("href")).toBe("https://so.ch/");
  expect(source.parentElement!.textContent).toMatch(`Weissenstein is ${when}. Source`);
  const both = `Furka closed, as of 26 December 2026, and ${when}`;
  await fireEvent.click(screen.getByRole("button", { name: both }));
  const first = screen.getByRole("link", { name: "Source for Furka" });
  expect(first.parentElement!.textContent).toMatch(
    `Furka is closed, as of 26 December 2026. Source Also ${when}. Source`,
  );
  expect(screen.getByRole("link", { name: "Second source for Furka" })).toBeTruthy();
});

test("FR21: the signs of closed passes have names once there is space", async () => {
  zoom = 8;
  render(RideMap, { start: null, loops: [], selected: null, onpick: () => false, closed: [FURKA] });
  const box = (await screen.findByRole("button", { name: /^Furka closed/ })).parentElement!;
  expect(box.classList).not.toContain("near");
  zoom = 9;
  calls.zoom!({});
  expect(box.classList).toContain("near");
  zoom = 8;
  calls.zoom!({});
  expect(box.classList).not.toContain("near");
});

test("FR4, FR21: a tap on a sign picks the place under the finger, and with the keyboard the pass", async () => {
  const picked = vi.fn(() => true);
  const outside = vi.fn();
  const props = { start: null, loops: [], selected: null, onpick: picked };
  const { container } = render(RideMap, { ...props, closed: [FURKA] });
  const sign = await screen.findByRole("button", { name: /^Furka closed/ });
  container.addEventListener("click", outside);
  await fireEvent.click(sign, { detail: 1, clientX: 8435, clientY: -46_590 });
  expect(picked).toHaveBeenLastCalledWith([8.435, 46.59]);
  await fireEvent.click(sign, { detail: 0 });
  expect(picked).toHaveBeenLastCalledWith([8.415, 46.5726]);
  expect(outside).not.toHaveBeenCalled(); // Or the map would pick a place too.
});

test("QR6: a sign out of sight comes into sight with the focus, and the focus is never lost", async () => {
  const susten = { ...FURKA, name: "Susten", lon: 8.4466 };
  const props = { start: null, loops: [], selected: null, onpick: () => false };
  const { rerender } = render(RideMap, { ...props, closed: [FURKA, susten] });
  const sign = (name: string) => screen.findByRole("button", { name: new RegExp(`^${name} cl`) });
  jumps.length = 0;
  (await sign("Furka")).focus(); // In jsdom, the map has no size, so everything is out of sight.
  expect(jumps).toEqual([{ center: [8.415, 46.5726] }]);
  await rerender({ closed: [FURKA] });
  expect(document.activeElement).toBe(await sign("Furka"));
  await fireEvent.click(await sign("Furka"));
  screen.getByRole("link", { name: "Source for Furka" }).focus();
  await rerender({ closed: [FURKA, susten] });
  expect(document.activeElement).toBe(await sign("Furka"));
  await rerender({ closed: [susten] });
  expect(document.activeElement?.tagName).toBe("CANVAS");
});

test("QR6: the map is at the next ride after 0.3 s, however far the rider has zoomed in", async () => {
  const { rerender } = show(false);
  await vi.waitFor(() => expect(fits).not.toHaveLength(0));
  fits.length = 0;
  const other = { ...RIDE, line: RIDE.line.toReversed() };
  await rerender({ loops: [RIDE, other], selected: other });
  await vi.waitFor(() =>
    expect(fits).toMatchObject([{ linear: true, duration: 300, animate: true }]),
  );
  window.matchMedia = () => ({ matches: true }) as MediaQueryList; // Reduced motion
  await rerender({ selected: RIDE });
  await vi.waitFor(() => expect(fits.at(-1)).toMatchObject({ animate: false }));
});

test("FR54: the rain on the map changes without a gap, and none stays once it is off", async () => {
  const corners = [] as never;
  const { rerender } = show(false);
  await rerender({ rain: { image: "radar", corners } });
  await vi.waitFor(() => expect(layers).toHaveProperty("rain"));
  updates.length = 0;
  await rerender({ rain: { image: "15:00", corners } });
  expect(updates).toEqual(["15:00"]);
  expect(layers).toHaveProperty("rain");
  await rerender({ rain: null });
  expect(layers).not.toHaveProperty("rain");
});

test("QR6, QR18: another theme changes the map and its rain at once, without loading them again", async () => {
  delete below.rain;
  const { rerender } = show(false);
  await rerender({ rain: { image: "radar", corners: [] as never } });
  await vi.waitFor(() => expect(below.rain).toBe("others"));
  expect(painted).toMatchObject({
    "rain raster-brightness-min": 0,
    "names text-color": "rgb(1, 2, 3)",
  });
  expect(signs.tree).toBe(10);
  const light = { ...painted };
  delete layers.rain;
  updates.length = 0;
  document.documentElement.dataset.theme = "dark";
  await vi.waitFor(() => expect(below.rain).toBe("names"));
  expect(painted).toMatchObject({ "rain raster-brightness-min": 1, "rain raster-hue-rotate": 180 });
  expect(painted["names text-color"]).not.toBe(light["names text-color"]);
  expect(signs.tree).toBeGreaterThan(200);
  document.documentElement.dataset.theme = "light";
  await vi.waitFor(() => expect(below.rain).toBe("others"));
  expect(painted).toEqual(light);
  expect(signs.tree).toBe(10);
  expect(layers).not.toHaveProperty("rain"); // Nobody added it again.
  expect(updates).toEqual([]);
});

test("QR6, FR24: the rides on the map get the colours of each theme at once", async () => {
  show(false);
  for (const name of ["dark", "light", "hc-dark", "hc-light"] as const) {
    document.documentElement.dataset.theme = name;
    const { route, halo, other } = COLOURS[name];
    await vi.waitFor(() => expect(painted["route line-color"], name).toBe(route));
    expect(painted["route-outline line-color"], name).toBe(halo);
    expect(painted["others line-color"], name).toBe(other);
  }
});

test("QR18: the map gets its rain and theme back after the browser took its graphics away", async () => {
  document.documentElement.dataset.theme = "dark";
  delete below.rain;
  const { rerender } = show(false);
  await rerender({ rain: { image: "radar", corners: [] as never } });
  await vi.waitFor(() => expect(below.rain).toBe("names"));
  calls.webglcontextlost!({});
  await tick();
  // What MapLibre has kept has other names for the same colours.
  const own = (id: string) => ({ id, type: "line", paint: { "line-color": "#a60d18" } });
  const kept = {
    sources: { map: {}, route: {}, rain: {}, shadows: {} },
    layers: ["names", "rain", "shadows", "route"].map(own),
  };
  expect(calls.style!(kept)).toEqual({
    sources: { map: {}, route: {} },
    layers: ["names", "route"].map(own),
  });
  for (const from of [painted, below, layers, signs]) for (const key in from) delete from[key];
  document.documentElement.dataset.theme = "light"; // Meanwhile, in the background
  await vi.waitFor(() => expect(mapTheme.isDark).toBe(false));
  await tick();
  expect([painted, below]).toEqual([{}, {}]); // MapLibre would fail.
  calls["style.load"]!({});
  await vi.waitFor(() => expect(below.rain).toBe("others"));
  expect(layers).toHaveProperty("rain");
  expect(painted).toMatchObject({
    "rain raster-brightness-min": 0,
    "names text-color": "rgb(1, 2, 3)",
  });
  delete signs.tree; // Loaded again
  calls.idle!({});
  expect(signs.tree).toBe(10);
  document.documentElement.dataset.theme = "dark";
  await vi.waitFor(() => expect(below.rain).toBe("names"));
  document.documentElement.dataset.theme = "light";
  await vi.waitFor(() => expect(below.rain).toBe("others"));
});

test("FR53: the map shows each new picture of the shadows, and none once they are off", async () => {
  const canvas = document.createElement("canvas");
  const corners = [] as never;
  const { rerender } = show(false);
  await rerender({ shadows: { canvas, corners } });
  await vi.waitFor(() => expect(layers.shadows).toBe(canvas));
  expect(plays).toEqual([canvas]);
  await rerender({ shadows: { canvas, corners } }); // The next picture, on the same canvas
  expect(plays).toEqual([canvas, canvas]);
  await rerender({ shadows: null });
  expect(layers).not.toHaveProperty("shadows");
});

test("FR24: the map and the chart show the same place on the ride", async () => {
  let share: number | null = null;
  const { rerender } = render(RideMap, {
    start: null,
    loops: [RIDE],
    selected: RIDE,
    onpick: () => false,
    get share() {
      return share;
    },
    set share(value) {
      share = value;
    },
  });
  await vi.waitFor(() => expect(shown.route).toBeTruthy());
  const at = (lng: number, lat: number, target = document.body as Element) => ({
    lngLat: { lng, lat },
    point: { x: lng * 1000, y: -lat * 1000 },
    originalEvent: { target },
  });
  await vi.waitFor(() => {
    calls.mousemove!(at(8.6, 47.05));
    expect(share).toBeCloseTo(0.5, 2);
  });
  calls.mousemove!(at(8.6, 47.09)); // Too far away
  expect(share).toBeNull();
  // A phone sends all of them for a tap.
  for (const name of ["mousemove", "click", "mouseout"]) calls[name]!(at(8.6, 47.05));
  expect(share).toBeCloseTo(0.5, 2);
  for (const name of ["mousemove", "mouseout"]) calls[name]!(at(8.6, 47.05));
  expect(share).toBeNull();
  // After a tap on the chart, the phone can say that a mouse left the map.
  share = 0.2;
  calls.mouseout!({});
  expect(share).toBe(0.2);
  await rerender({ share: 0 });
  expect(placed.at(-1)).toEqual([8.5, 47]);
  await rerender({ selected: null });
  expect(placed.at(-1)).toBeNull(); // Nothing is left on an empty map.
  await rerender({ selected: RIDE });
  await rerender({ share: null });
  expect(placed.at(-1)).toBeNull();
});

test("QR21: a grey ride can be chosen on the map, but not where the chosen one is", async () => {
  const grey = {
    ...RIDE,
    id: "grey",
    name: "Ibergeregg",
    metres: 98_000,
    line: [
      [8.5, 47],
      [8.6, 47.05],
      [8.7, 47.05],
    ],
  } as unknown as Loop;
  const chosen: string[] = [];
  const props = { start: null, loops: [RIDE, grey], selected: RIDE, onpick: () => false };
  const { rerender } = render(RideMap, {
    ...props,
    onselect: (loop: Loop) => chosen.push(loop.name),
  });
  await vi.waitFor(() => expect(shown.others?.features).toHaveLength(1));
  const at = (lng: number, lat: number, target = document.body as Element) => ({
    lngLat: { lng, lat },
    point: { x: lng * 1000, y: -lat * 1000 },
    originalEvent: { target },
  });
  calls.mousemove!(at(8.69, 47.053));
  expect(offered).toEqual({ id: "grey", text: "Click to select: Ibergeregg (98 km)" });
  const sign = document.createElement("button"); // Of a closed pass. A click would open it.
  sign.className = "closed";
  calls.mousemove!(at(8.69, 47.053, sign));
  expect(offered).toEqual({ id: "", text: "" });
  calls.mousemove!(at(8.69, 47.053));
  calls.mouseout!({});
  expect(offered).toEqual({ id: "", text: "" });
  await rerender({ pointed: props.loops.find((loop) => loop.id === "grey") }); // On its card
  expect(offered).toEqual({ id: "grey", text: "" });
  await rerender({ pointed: null });
  expect(offered).toEqual({ id: "", text: "" });
  calls.click!(at(8.55, 47.025)); // Both use this road.
  calls.click!(at(8.69, 47.075)); // Between them
  expect(chosen).toEqual([]);
  calls.click!(at(8.69, 47.053));
  expect(chosen).toEqual(["Ibergeregg"]);
  calls.mousemove!(at(8.69, 47.053));
  await rerender({ onselect: undefined }); // For example while a place is picked
  expect(offered.text).toBe("");
  calls.click!(at(8.69, 47.053));
  expect(chosen).toHaveLength(1);
});

test("QR6: the first rides appear softly on the map", async () => {
  const props = { start: null, loops: [] as Loop[], selected: null, onpick: () => false };
  const { rerender } = render(RideMap, props);
  await vi.waitFor(() => expect(painted["route line-opacity"]).toBe(0));
  await rerender({ loops: [RIDE], selected: RIDE });
  const now = () => [painted["route line-opacity"], painted["others line-opacity"]];
  await vi.waitFor(() => expect(now()).toEqual([1, 1]));
  await rerender({ loops: [], selected: null });
  expect(now()).toEqual([0, 0]);

  let finish = () => {};
  drawing = new Promise((done) => (finish = done));
  await rerender({ loops: [RIDE], selected: RIDE });
  expect(now()).toEqual([0, 0]); // The lines aren't there yet.
  await rerender({ loops: [], selected: null });
  finish();
  await new Promise((done) => setTimeout(done));
  expect(now()).toEqual([0, 0]); // Too late
  drawing = Promise.resolve();
});

test("QR21, FR24: a grey ride is also found on a map that the rider has turned", async () => {
  const line = [
    [8.6, 47.05],
    [8.7, 47.05],
  ];
  const grey = { ...RIDE, id: "grey", line } as unknown as Loop;
  const props = { start: null, loops: [grey], selected: null, onpick: () => false };
  render(RideMap, { ...props, onselect: () => {} });
  await vi.waitFor(() => expect(shown.others?.features).toHaveLength(1));
  for (const eighths of [0, 1, 2, 3, 4, 5, 6, 7]) {
    turned = (eighths * Math.PI) / 4;
    const [lng, lat] = [8.65, 47.055]; // 5 pixels beside the ride
    const [x, y] = [lng * 1000, -lat * 1000];
    const [cos, sin] = [Math.cos(turned), Math.sin(turned)];
    calls.mouseout!({});
    calls.mousemove!({
      lngLat: { lng, lat },
      point: { x: x * cos - y * sin, y: x * sin + y * cos },
      originalEvent: { target: document.body },
    });
    expect(offered.id, `turned by ${eighths * 45} degrees`).toBe("grey");
  }
});

/** The passes are 1000 px apart for each degree. */
const tap = (lon: number, lat: number) =>
  calls.click!({ lngLat: { lng: lon, lat }, point: { x: lon * 1000, y: -lat * 1000 } });
const dots = () =>
  (shown.passes?.features ?? []) as unknown as { properties: { name: string; isIn: boolean } }[];

test("FR62: a tap on a pass chooses it, and only while the rider chooses passes", async () => {
  const onchoose = vi.fn();
  const picked = vi.fn(() => true);
  const props = { start: null, loops: [], selected: null, onpick: picked, onchoose };
  delete shown.passes;
  const { rerender } = render(RideMap, props);
  await vi.waitFor(() => expect(shown.passes?.features).toEqual([]));
  tap(9.8377, 46.5824); // Albula
  expect(onchoose).not.toHaveBeenCalled();
  expect(picked).toHaveBeenCalledOnce();
  await rerender({ chosen: ["albula"] });
  expect(dots()).toHaveLength(PASSES.length);
  expect(dots().filter((one) => one.properties.isIn)).toMatchObject([
    { properties: { name: "Albula" } },
  ]);
  tap(9.84, 46.583);
  expect(onchoose).toHaveBeenLastCalledWith("albula");
  expect(picked).toHaveBeenCalledOnce();
  tap(9.86, 46.583); // Beside it
  expect(onchoose).toHaveBeenCalledOnce();
  expect(picked).toHaveBeenCalledTimes(2);
  calls.mousemove!({
    lngLat: { lng: 9.8377, lat: 46.5824 },
    point: { x: 9837.7, y: -46_582.4 },
    originalEvent: { target: document.body },
  });
  expect(offered.text).toBe("Albula");
});

test("FR62: where several passes are close together, a box asks which ones", async () => {
  // One after the other, as far apart as they can be for one tap in between.
  const [a, b] = PASSES.flatMap((one, i) =>
    PASSES.slice(i + 1).map((two) => [one, two] as const),
  ).sort(([a, b], [c, d]) => gap(a, b) - gap(c, d))[0]!;
  window.matchMedia = () => ({ matches: true }) as MediaQueryList; // A finger
  let chosen: string[] = [];
  delete shown.passes;
  const picked = vi.fn(() => true);
  const props = { start: null, loops: [], selected: null, onpick: picked };
  const { rerender } = render(RideMap, { ...props, chosen });
  const onchoose = (id: string) => {
    chosen = [...chosen, id];
    void rerender({ chosen });
  };
  await rerender({ onchoose });
  await vi.waitFor(() => expect(dots()).toHaveLength(PASSES.length));
  const middle = [(a.lon + b.lon) / 2, (a.lat + b.lat) / 2] as const;
  turned = 0;
  scale = 20 / gap(a, b) / 1000; // Both within reach
  jumps.length = fits.length = 0;
  calls.click!({
    lngLat: { lng: middle[0], lat: middle[1] },
    point: { x: middle[0] * 1000 * scale, y: -middle[1] * 1000 * scale },
  });
  const box = within(await screen.findByRole("group", { name: "Which passes?" }));
  expect(chosen).toEqual([]);
  for (const { id, name } of [a, b]) {
    await fireEvent.click(box.getByRole("button", { name, pressed: false }));
    expect(chosen).toContain(id);
    expect(box.getByRole("button", { name, pressed: true })).toBeTruthy();
  }
  expect([...jumps, ...fits]).toEqual([]); // The map doesn't move.
  tap(0, 0);
  expect(picked).not.toHaveBeenCalled(); // That tap only closes the box.
  await fireEvent.keyDown(box.getByRole("button", { name: a.name }), { key: "Escape" });
  expect(screen.queryByRole("group", { name: "Which passes?" })).toBeNull();
  expect(document.activeElement?.tagName).toBe("CANVAS");
  scale = 1;
});
const gap = (a: Pass, b: Pass) => Math.hypot(a.lon - b.lon, a.lat - b.lat);
