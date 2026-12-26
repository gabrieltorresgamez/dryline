import { render } from "@testing-library/svelte";
import { beforeEach, expect, test, vi } from "vitest";
import type { Loop } from "./api";
import RideMap from "./RideMap.svelte";

// jsdom has no WebGL, so this map only keeps what it is told.
const { shown, gestures, turn, calls, placed, offered } = vi.hoisted(() => ({
  calls: {} as Record<string, (event: unknown) => void>,
  placed: [] as unknown[],
  offered: { id: "" as unknown, text: "" },
  shown: {} as Record<string, { features: { properties: { sign?: string } }[] }>,
  gestures: { isOn: false, enable: () => {}, disable: () => {} },
  turn: new EventTarget(),
}));

vi.mock("maplibre-gl", () => {
  class Map {
    cooperativeGestures = gestures;
    touchZoomRotate = { disableRotation: () => {} };
    constructor(options: { cooperativeGestures: boolean }) {
      gestures.isOn = options.cooperativeGestures;
      gestures.enable = () => (gestures.isOn = true);
      gestures.disable = () => (gestures.isOn = false);
    }
    on(name: string, call: () => void) {
      calls[name] = call;
      if (name === "load") setTimeout(call);
    }
    project([lon, lat]: [number, number]) {
      return { x: lon * 1000, y: lat * 1000 };
    }
    addSource() {}
    getSource(id: string) {
      return { setData: (data: (typeof shown)[string]) => (shown[id] = data) };
    }
    addControl() {}
    addLayer() {}
    addImage() {}
    setFilter(_: string, filter: unknown[]) {
      offered.id = filter[2];
    }
    getCanvas() {
      return document.createElement("canvas");
    }
    setMaxZoom() {}
    resize() {}
    remove() {}
    fitBounds() {}
    getBounds() {}
    queryRenderedFeatures() {
      return [];
    }
  }
  class Other {}
  class Popup {
    setLngLat = () => this;
    addTo = () => this;
    remove = () => (offered.text = "");
    setText = (text: string) => {
      offered.text = text;
      return this;
    };
  }
  class Marker {
    setLngLat(place: unknown) {
      placed.push(place);
      return this;
    }
    addTo() {
      return this;
    }
    remove() {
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
  window.matchMedia = () => Object.assign(turn, { matches: false }) as unknown as MediaQueryList;
  HTMLCanvasElement.prototype.getContext = (() =>
    new Proxy({}, { get: () => () => {}, set: () => true })) as never;
});

const show = (hasPlaces: boolean) =>
  render(RideMap, { start: null, loops: [RIDE], selected: RIDE, hasPlaces, onpick: () => true });

test("FR8: the map shows fuel stations and rest stops only if they are wanted", async () => {
  const { rerender } = show(false);
  await vi.waitFor(() => expect(shown.route?.features).toHaveLength(1));
  expect(shown.places!.features).toEqual([]);
  await rerender({ hasPlaces: true });
  expect(shown.places!.features.map((one) => one.properties.sign)).toEqual(["fill", "rest"]);
});

test("QR17: a turned phone can need two fingers on the map, and then one again", async () => {
  show(false);
  await vi.waitFor(() => expect(shown.route).toBeTruthy());
  expect(gestures.isOn).toBe(false);
  turn.dispatchEvent(Object.assign(new Event("change"), { matches: true }));
  expect(gestures.isOn).toBe(true);
  turn.dispatchEvent(Object.assign(new Event("change"), { matches: false }));
  expect(gestures.isOn).toBe(false);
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
  const at = (lng: number, lat: number) => ({
    lngLat: { lng, lat },
    point: { x: lng * 1000, y: lat * 1000 },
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
  await rerender({ share: 0 });
  expect(placed.at(-1)).toEqual([8.5, 47]);
  await rerender({ selected: null });
  expect(placed.at(-1)).toBeNull(); // Nothing is left on an empty map.
  await rerender({ selected: RIDE });
  await rerender({ share: null });
  expect(placed.at(-1)).toBeNull();
});

test("QR21: a grey ride can be chosen on the map, but not where the orange one is", async () => {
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
  const at = (lng: number, lat: number) => ({
    lngLat: { lng, lat },
    point: { x: lng * 1000, y: lat * 1000 },
  });
  calls.mousemove!(at(8.69, 47.053));
  expect(offered).toEqual({ id: "grey", text: "Click to select: Ibergeregg (98 km)" });
  calls.mouseout!({});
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
