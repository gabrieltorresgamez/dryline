import { beforeEach, expect, test, vi } from "vitest";
import { DEFAULT_LIMITS, DEFAULT_ROADS, type Ride, type Suggestions } from "./api";
import type { Own } from "./own";
import {
  DEFAULT_PREFERENCES,
  drop,
  dropEverything,
  keepPanel,
  loadPanel,
  everything,
  keep,
  keepPreferences,
  loadPreferences,
  loadRides,
  rideId,
  type Saved,
} from "./saved";

const found = {
  loops: [
    {
      line: [
        [8, 47],
        [8.001, 47],
        [8.002, 47],
      ],
    },
  ],
} as unknown as Suggestions;
const ride = (id: string, isFavourite = true): Saved => ({
  id,
  name: id,
  isFavourite,
  loaded: "2027-07-03T06:00:00Z",
  found,
  plan: null,
  hash: `#${id}`,
});

beforeEach(() => localStorage.clear());

test("FR29: rides stay until they are deleted, and a newer version replaces the old one", () => {
  let rides = keep([], ride("a"))!;
  rides = keep(rides, ride("b"))!;
  rides = keep(rides, { ...ride("a", false), name: "new", loaded: "2027-07-04T06:00:00Z" })!;
  expect(loadRides()).toEqual(rides);
  expect(rides.map(({ id, name, isFavourite }) => [id, name, isFavourite])).toEqual([
    ["a", "a", true],
    ["b", "b", true],
  ]);
  expect(rides[0]!.loaded).toBe("2027-07-04T06:00:00Z");
  expect(rides[0]!.found.loops[0]!.line).toHaveLength(2); // Thinned
  expect(drop(rides, "a").map(({ id }) => id)).toEqual(["b"]);
  expect(loadRides()).toHaveLength(1);
});

test("FR46: the last five opened rides are kept besides the favourites", () => {
  let rides = keep([], ride("favourite"))!;
  for (const id of "1234567") rides = keep(rides, ride(id, false))!;
  expect(rides.map(({ id }) => id)).toEqual(["7", "6", "5", "4", "3", "favourite"]);
});

test("without room, nothing that was saved before is lost", () => {
  const rides = keep([], ride("a"))!;
  const full = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new DOMException("full", "QuotaExceededError");
  });
  expect(keep(rides, ride("b"))).toBeNull();
  full.mockRestore();
  expect(loadRides().map(({ id }) => id)).toEqual(["a"]);
});

test("FR29: damaged data and settings of an older version don't stop the app", () => {
  localStorage.setItem("dryline-rides", "{broken");
  localStorage.setItem(
    "dryline-preferences",
    '{"leave":"07:00","back":"12:00","riding":300,"limits":{"rain":1}}',
  );
  for (const width of ['"wide"', "0", "-5", "1e999"]) {
    localStorage.setItem("dryline-panel", width);
    expect(loadPanel()).toBeNull();
  }
  expect(loadRides()).toEqual([]);
  expect(loadPreferences()).toEqual({
    ...DEFAULT_PREFERENCES,
    riding: 300, // But not the times (FR1).
    limits: { ...DEFAULT_LIMITS, rain: 1 },
  });
});

test("FR29: everything can be saved as a file and deleted", () => {
  keep([], ride("a"));
  keepPreferences({ ...DEFAULT_PREFERENCES, riding: 300 });
  keepPanel(500);
  const copy = JSON.parse(everything());
  expect([copy.rides[0].id, copy.preferences.riding, copy.panel]).toEqual(["a", 300, 500]);
  dropEverything();
  expect(localStorage).toHaveLength(0);
});

test("the same stops on another day are the same ride, but other roads aren't", () => {
  const own: Own = {
    name: "",
    publicName: "",
    waypoints: [],
    end: null,
    privatePlaces: [],
    notes: [],
  };
  const asked = { start: { name: "", position: [8, 47] }, date: "a", roads: DEFAULT_ROADS } as Ride;
  expect(rideId(own, asked)).toBe(rideId(own, { ...asked, date: "b" }));
  const unpaved = { ...DEFAULT_ROADS, unpaved: true };
  expect(rideId(own, asked)).not.toBe(rideId(own, { ...asked, roads: unpaved }));
});
