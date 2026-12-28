<script module lang="ts">
  import type { Position } from "./api";

  /** Mountain shadows for the map. Each new picture is on the same canvas. */
  export interface Shadows {
    canvas: HTMLCanvasElement;
    corners: [Position, Position, Position, Position];
  }

  /** The time of a picture, in ms, and whether that is an arrival or now. */
  export interface Shown {
    time: number;
    isArrival: boolean;
  }
</script>

<script lang="ts">
  import { untrack } from "svelte";
  import { heightGrid } from "./api";
  import { mapTheme } from "./darkmap.svelte";
  import { AREA, HEIGHT, WIDTH } from "./shadows";

  let {
    shadows = $bindable(),
    shown = $bindable(),
    told = $bindable(),
    wanted,
  }: {
    shadows: Shadows | null;
    /** What the map shows, which can be a moment behind the rider. */
    shown: Shown | null;
    /** What the rider has to know about them. "": they are off. */
    told: string;
    wanted: Shown;
  } = $props();

  let isOn = $state(false);
  let isMissing = $state(false);
  let isNight = $state(false);

  let worker = $state.raw<Worker>();
  /** What the worker is calculating. */
  let asked: Shown | null = null;
  /** The colours of the newest picture that it was asked for. */
  let isDark = false;

  /** Only the newest time counts, however fast the rider moves along the way. */
  function ask() {
    if (!worker || asked) return;
    const isSame = shown?.time === wanted.time && shown.isArrival === wanted.isArrival;
    if (isSame && isDark === mapTheme.isDark) return;
    asked = wanted;
    isDark = mapTheme.isDark;
    worker.postMessage([wanted.time, isDark]);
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
      shown = asked;
      isNight = !picture;
      asked = null;
      ask();
    };
    heightGrid().then((grid) => {
      if (isGone) return;
      helper.postMessage(grid, [grid]);
      worker = helper;
    }, fail);
    return () => {
      isGone = true;
      helper.terminate();
      worker = undefined;
      asked = shown = shadows = null;
    };
  }

  $effect(() => {
    if (isOn) return untrack(start);
  });
  $effect(() => {
    void [worker, wanted, mapTheme.isDark];
    untrack(ask);
  });

  function toggle() {
    isOn = !isOn;
    isMissing = false;
  }

  $effect(() => {
    if (!isOn) told = "";
    else if (isMissing) told = "not available right now";
    else if (!shown) told = "loading…";
    else if (isNight) told = "the sun is down";
    else told = "without trees or buildings. Hatched, farther out: unknown";
  });
</script>

<button type="button" class="control" aria-pressed={isOn} onclick={toggle}>
  <span class="long">Mountain</span> shadows
</button>
