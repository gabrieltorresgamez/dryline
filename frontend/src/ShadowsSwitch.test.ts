import { fireEvent, render, screen } from "@testing-library/svelte";
import { afterEach, expect, test, vi } from "vitest";
import Shadows, { type Shadows as Picture } from "./Shadows.svelte";

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

test("FR53, QR18: the label says what is missing, follows the clock after a sleep, and nothing stays once it is off", async () => {
  vi.useFakeTimers({ now: new Date("2027-07-03T08:00:00Z"), toFake: ["Date"] });
  const asked: number[] = [];
  let answer = () => {};
  vi.stubGlobal(
    "Worker",
    class {
      onmessage?: (event: unknown) => void;
      postMessage(data: unknown) {
        if (typeof data !== "number") return;
        asked.push(data);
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
  render(Shadows, {
    arrival: null,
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
  await label("Now, 10:00. Without trees and buildings. Hatched and farther out: unknown.");
  expect(drawn).toHaveBeenCalledOnce();
  expect(picture).not.toBeNull();
  // The phone sleeps for five hours.
  vi.setSystemTime(new Date("2027-07-03T13:00:00Z"));
  await fireEvent(document, new Event("visibilitychange"));
  await vi.waitFor(() => expect(asked).toHaveLength(2));
  answer();
  await label("Now, 15:00.");
  await fireEvent.click(button);
  expect(picture).toBeNull();
  answer(); // Too late
  expect(picture).toBeNull();
});
