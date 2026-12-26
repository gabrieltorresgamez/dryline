import { render } from "@testing-library/svelte";
import { beforeEach, expect, test, vi } from "vitest";
import type { Loop } from "./api";
import RideMap from "./RideMap.svelte";

// jsdom has no WebGL, so this map only keeps what it is told.
const { shown, gestures, turn } = vi.hoisted(() => ({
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
      if (name === "load") setTimeout(call);
    }
    addSource() {}
    getSource(id: string) {
      return { setData: (data: (typeof shown)[string]) => (shown[id] = data) };
    }
    addControl() {}
    addLayer() {}
    addImage() {}
    setMaxZoom() {}
    resize() {}
    remove() {}
    fitBounds() {}
    getBounds() {}
  }
  class Other {}
  return {
    Map,
    Marker: Other,
    Popup: Other,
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
