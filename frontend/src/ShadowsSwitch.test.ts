import { fireEvent, render, screen } from "@testing-library/svelte";
import { afterEach, expect, test, vi } from "vitest";
import Overlays from "./Overlays.svelte";
import type { RainPicture } from "./api";
import type { Shadows as Picture } from "./Shadows.svelte";

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

test("FR53, QR18: the label says what is missing, follows the clock after a sleep, and nothing stays once it is off", async () => {
  vi.useFakeTimers({ now: new Date("2027-07-03T08:00:00Z"), toFake: ["Date"] });
  const asked: number[] = [];
  const dark: boolean[] = [];
  let answer = () => {};
  vi.stubGlobal(
    "Worker",
    class {
      onmessage?: (event: unknown) => void;
      postMessage(data: unknown) {
        if (!Array.isArray(data)) return;
        asked.push(data[0]);
        dark.push(data[1]);
        answer = () => this.onmessage?.({ data: new Uint8ClampedArray(4) });
      }
      terminate() {}
    },
  );
  vi.stubGlobal("ImageData", class {});
  vi.stubGlobal("fetch", async () => new Response(new ArrayBuffer(8)));
  const drawn = vi.fn();
  HTMLCanvasElement.prototype.getContext = (() => ({ putImageData: drawn })) as never;
  let picture: Picture | null = null;
  render(Overlays, {
    arrival: null,
    ride: null,
    rain: null,
    get shadows() {
      return picture;
    },
    set shadows(value) {
      picture = value;
    },
  });
  const button = screen.getByRole("button", { name: "Mountain shadows" });
  await fireEvent.click(button);
  await vi.waitFor(() => expect(asked).toHaveLength(1));
  answer();
  const label = async (text: string) =>
    vi.waitFor(() =>
      expect(document.querySelector(".card")!.textContent!.replace(/\s+/g, " ")).toContain(text),
    );
  await label("Now, 10:00. Shadows: without trees or buildings. Hatched, farther out: unknown.");
  expect(drawn).toHaveBeenCalledOnce();
  expect(picture).not.toBeNull();
  // Another theme while the worker is busy with the next picture
  expect(dark).toEqual([false]);
  document.documentElement.dataset.theme = "dark";
  await vi.waitFor(() => expect(dark).toEqual([false, true]));
  document.documentElement.dataset.theme = "light";
  await new Promise((resolve) => setTimeout(resolve));
  answer();
  await vi.waitFor(() => expect(dark).toEqual([false, true, false]));
  answer();
  asked.length = 1; // The times count again from here.
  // The phone sleeps for five hours.
  vi.setSystemTime(new Date("2027-07-03T13:00:00Z"));
  await fireEvent(document, new Event("visibilitychange"));
  await vi.waitFor(() => expect(asked).toHaveLength(2));
  answer();
  await label("Now, 15:00.");
  // With the rain, the time is there once.
  vi.stubGlobal("fetch", async () =>
    Response.json({ measured: "2027-07-03T12:55:00Z", is_old: false, corners: [], steps: [] }),
  );
  await fireEvent.click(screen.getByRole("button", { name: "Rain" }));
  await label("Now, 15:00. Rain: measured 14:55. Shadows: without");
  await fireEvent.click(button);
  expect(picture).toBeNull();
  answer(); // Too late
  expect(picture).toBeNull();
});

test("FR54, QR18: picture and text are for the same hour, get old, and come back soon after an error", async () => {
  const start = Date.parse("2027-07-03T08:00:00Z");
  const HOUR = 3600_000;
  vi.useFakeTimers({ now: start, toFake: ["Date", "setInterval", "clearInterval"] });
  const time = (hours: number) => new Date(start + hours * HOUR).toISOString();
  type Mode = "good" | "unknown" | "down";
  let mode: Mode = "down";
  let asked = 0;
  let hold: Promise<void> | null = null;
  vi.stubGlobal("fetch", async (url: string) => {
    if (url.startsWith("/api/radar"))
      return Response.json({
        measured: new Date().toISOString(),
        is_old: false,
        image: "radar",
        corners: [],
        steps: [],
      });
    asked++;
    const now: Mode = mode;
    const image = `${now} ${asked}`;
    const checked = new Date(Date.now() - HOUR).toISOString();
    await hold;
    if (now === "down") return new Response(null, { status: 503 });
    const known = now === "good" ? { run: checked, checked } : { run: null, checked: null };
    const state = now === "good" ? "new" : "unknown";
    return Response.json({
      hours: [{ start: time(2), state, image, ...known }],
      corners: [],
      steps: [],
    });
  });
  let picture: RainPicture | null = null;
  render(Overlays, {
    arrival: start + 2.5 * HOUR,
    ride: { from: start + 2 * HOUR, to: start + 2.6 * HOUR },
    shadows: null,
    get rain() {
      return picture;
    },
    set rain(value) {
      picture = value;
    },
  });
  const minutes = (count: number) => vi.advanceTimersByTimeAsync(count * 60_000);
  const shows = (text: string, image: string | undefined) =>
    vi.waitFor(() => {
      expect(document.querySelector(".card")!.textContent).toContain(text);
      expect(picture?.image).toBe(image);
    });
  await fireEvent.click(screen.getByRole("button", { name: "Rain" }));
  await shows("Rain: the forecast isn't available right now.", undefined); // Never the radar
  mode = "unknown"; // The server has just started.
  await minutes(5);
  await shows("Rain: no forecast for 12:00–13:00.", "unknown 2");
  mode = "good";
  await minutes(5);
  await shows("Rain: forecast from 09:10 for 12:00–13:00. Showers can be elsewhere.", "good 3");
  await minutes(29);
  expect(asked).toBe(3);
  await minutes(1);
  await shows("Rain: forecast from 09:40 for", "good 4");
  // An answer that is overtaken by a newer one doesn't count.
  let release = () => {};
  hold = new Promise((resolve) => (release = resolve));
  await minutes(30);
  hold = null;
  await fireEvent(document, new Event("visibilitychange"));
  await shows("Rain: forecast from 10:10 for", "good 6");
  release();
  await minutes(1);
  await shows("Rain: forecast from 10:10 for", "good 6");
  // Its age counts from the server's last check, not from the answer.
  mode = "down";
  await minutes(118);
  await shows("Rain: forecast from 10:10 for", "good 6");
  await minutes(3);
  await shows("Rain: old forecast from 10:10 for", "good 6");
  await minutes(20 * 60);
  await shows("Rain: old forecast from Sat 3 Jul, 10:10 for", "good 6");
  await minutes(2 * 60);
  await shows("Rain: the forecast isn't available right now.", undefined);
});
