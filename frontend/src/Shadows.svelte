<script module lang="ts">
  import type { Position } from "./api";

  /** Mountain shadows for the map. Each new picture is on the same canvas. */
  export interface Shadows {
    canvas: HTMLCanvasElement;
    corners: [Position, Position, Position, Position];
  }
</script>

<script lang="ts">
  import { untrack } from "svelte";
  import { heightGrid } from "./api";
  import { dayName, swissDate } from "./format";
  import { AREA, HEIGHT, WIDTH } from "./shadows";
  import { clock } from "./weather";

  let {
    shadows = $bindable(),
    arrival,
  }: {
    shadows: Shadows | null;
    /** In ms, at the place that the rider points at. null: they don't, so the time is now. */
    arrival: number | null;
  } = $props();

  const STEP = 5 * 60_000; // The sun moves about 1 degree.

  let isOn = $state(false);
  let isMissing = $state(false);
  let now = $state(Date.now());
  /** What the map shows, which can be a moment behind the rider. */
  let shown = $state.raw<{ time: number; isArrival: boolean; isNight: boolean } | null>(null);
  const wanted = $derived(Math.round((arrival ?? now) / STEP) * STEP);

  let worker = $state.raw<Worker>();
  /** What the worker is calculating. */
  let asked: { time: number; isArrival: boolean } | null = null;

  /** Only the newest time counts, however fast the rider moves along the way. */
  function ask() {
    const isArrival = arrival !== null;
    if (!worker || asked || (shown?.time === wanted && shown.isArrival === isArrival)) return;
    asked = { time: wanted, isArrival };
    worker.postMessage(wanted);
  }

  function start() {
    const canvas = document.createElement("canvas");
    [canvas.width, canvas.height] = [WIDTH, HEIGHT];
    const draw = canvas.getContext("2d")!;
    const helper = new Worker(new URL("./shadows.worker.ts", import.meta.url), { type: "module" });
    let isGone = false;
    const fail = () => {
      if (isGone) return;
      isMissing = true;
      shown = shadows = null;
    };
    helper.onerror = fail;
    helper.onmessage = ({ data: picture }: MessageEvent<Uint8ClampedArray<ArrayBuffer> | null>) => {
      if (isGone) return;
      if (picture) draw.putImageData(new ImageData(picture, WIDTH, HEIGHT), 0, 0);
      shadows = picture && { canvas, corners: AREA };
      shown = { ...asked!, isNight: !picture };
      asked = null;
      ask();
    };
    heightGrid().then((grid) => {
      if (isGone) return;
      helper.postMessage(grid, [grid]);
      worker = helper;
    }, fail);
    const timer = setInterval(() => (now = Date.now()), 60_000);
    return () => {
      isGone = true;
      clearInterval(timer);
      helper.terminate();
      worker = undefined;
      asked = shown = shadows = null;
    };
  }

  $effect(() => {
    if (isOn) return untrack(start);
  });
  $effect(() => {
    void [worker, wanted, arrival];
    untrack(ask);
  });

  function toggle() {
    isOn = !isOn;
    isMissing = false;
    now = Date.now();
  }
</script>

<!-- The page may have slept for hours. -->
<svelte:document onvisibilitychange={() => (now = Date.now())} />

<div class="shadows">
  <button type="button" class="control" aria-pressed={isOn} onclick={toggle}>
    <span class="long">Mountain</span> shadows
  </button>
  <div class="card meta-small" hidden={!isOn}>
    {#if shown}
      <p>
        <strong>
          {shown.isArrival ? "Your arrival, around" : "Now,"}
          {clock(new Date(shown.time).toISOString())}{shown.isArrival
            ? `, ${dayName(swissDate(shown.time))}`
            : ""}.
        </strong>
        {shown.isNight
          ? "The sun is down."
          : "Without trees and buildings. Hatched and farther out: unknown."}
      </p>
    {/if}
    <p role="status" class={{ hidden: !!shown }}>
      {#if isMissing}
        The mountain shadows aren't available right now.
      {:else if isOn && !shown}
        Loading the mountain shadows…
      {/if}
    </p>
  </div>
</div>

<style>
  .shadows {
    display: contents;
  }

  .control::first-letter {
    text-transform: uppercase;
  }

  /* Out of sight only, so that the name of the switch stays the same. */
  @media (max-width: 40rem) {
    .long {
      position: absolute;
      overflow: hidden;
      width: 1px;
      height: 1px;
      clip-path: inset(50%);
    }
  }

  /* Below all the switches, like the radar. */
  .card {
    order: 1;
    width: 100%;
    max-width: 22rem;
    padding: var(--space-2) var(--space-3);
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
    background: var(--canvas);
    font-variant-numeric: tabular-nums;
  }
</style>
