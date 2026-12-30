<script module lang="ts">
  /** How much of a computer's screen the chart takes from the map. */
  export type Dock = "low" | "compact" | "full";

  /** In px, after the rider dragged it. Kept for the next search. */
  let tall = $state<number | null>(null);
</script>

<script lang="ts">
  import type { Loop, Part } from "./api";
  import { ROUTE } from "./cardmap";
  import { kilometres } from "./format";
  import { heightProfile, type Height } from "./swisstopo";
  import {
    clock,
    conditions,
    hasOnlyAChance,
    isKnown,
    partAt,
    readoutAt,
    readoutOf,
    SOME_CHANCE,
    sunAlong,
    windAlong,
    windOf,
  } from "./weather";
  import WeatherNumbers from "./WeatherNumbers.svelte";

  let {
    loop,
    share = $bindable(),
    dock = $bindable(),
    isSimple,
    onheights,
  }: {
    loop: Loop;
    /** The place that the rider looks at, from 0 at the start to 1 at the end. */
    share: number | null;
    /** Below the map on a computer. Without it, the chart is part of the page. */
    dock?: Dock;
    /** Without the weather in numbers. */
    isSimple: boolean;
    onheights: (loop: Loop, heights: Height[]) => void;
  } = $props();

  let heights = $state.raw<Height[]>([]);
  let missing = $state(false);

  $effect(() => {
    const current = new AbortController();
    heights = loop.heights ?? [];
    missing = false;
    if (loop.heights) return; // From this device
    heightProfile(loop.line, AbortSignal.any([current.signal, AbortSignal.timeout(15000)]))
      .then((found) => {
        if (current.signal.aborted) return;
        heights = found;
        onheights(loop, found);
      })
      .catch(() => {
        if (!current.signal.aborted) missing = true;
      });
    return () => current.abort();
  });

  const parts = $derived(loop.forecast.parts);
  // Light rain stays visible, and 2 mm/h or more fills the height.
  const SCALE = 2;
  const wetness = (value: number) => Math.max(8, Math.min(value / SCALE, 1) * 100);
  const wettest = $derived(Math.max(0, ...parts.map((part) => part.rain ?? 0)));
  /** How much of a bar is certain to be reached, in %. Without a lowest value, no lighter part. */
  const certain = ({ rain, least_rain: least }: Part) =>
    least ? (wetness(least) / wetness(rain!)) * 100 : least === 0 ? 0 : 100;
  const hasRange = $derived(parts.some((part) => part.rain && certain(part) < 100));
  const hasChances = $derived(parts.some(hasOnlyAChance));
  // An empty strip would say nothing that the text doesn't.
  const hasStrip = $derived(
    wettest > 0 || hasChances || (isKnown(parts) && parts.some((part) => !part.is_complete)),
  );

  const STRETCHES = 6; // Few enough for an arrow and three digits each on a small phone.
  const suns = $derived(sunAlong(parts, loop.metres, STRETCHES));
  const hasSun = $derived(suns.some(Boolean)); // A row of only "?" would say nothing.
  const hasShadow = $derived(suns.some((sun) => sun === "shadow" || sun === "part_shadow"));
  const winds = $derived(windAlong(parts, loop.metres, STRETCHES));
  const hasWind = $derived(parts.some((part) => windOf(part) !== "unknown"));

  const WIDTH = 1000;
  const HEIGHT = 100;
  const top = $derived(Math.max(...heights.map((point) => point.height)));
  const bottom = $derived(Math.min(...heights.map((point) => point.height)));
  const length = $derived(heights.at(-1)?.distance || 1);
  /** From 0 at the lowest point to 1 at the highest. */
  const level = (height: number) => (height - bottom) / Math.max(top - bottom, 1);
  const line = $derived(
    heights
      .map(({ distance, height }) => {
        const x = (distance / length) * WIDTH;
        return `${x.toFixed(1)},${((1 - level(height)) * HEIGHT).toFixed(1)}`;
      })
      .join(" "),
  );

  /** The height at the chosen place, between the two points beside it. */
  const height = $derived.by(() => {
    if (share === null || !heights.length) return null;
    const at = share * length;
    const next = heights.findIndex(({ distance }) => distance >= at);
    if (next < 1) return heights.at(next)!.height;
    const [a, b] = [heights[next - 1]!, heights[next]!];
    const part = (at - a.distance) / (b.distance - a.distance);
    return a.height + part * (b.height - a.height);
  });

  /** What is known about the chosen place. */
  const said = $derived.by(() => {
    if (share === null) return null;
    const metres = share * loop.metres;
    const part = partAt(loop, share);
    return [
      kilometres(metres),
      height === null ? "height unknown" : `${Math.round(height)} m`,
      ...(part ? conditions(part, loop.forecast.is_old) : ["weather unknown"]),
    ];
  });

  /** The same cells for the whole ride and for one place, so nothing jumps. */
  const readout = $derived.by(() => {
    const part = share === null ? null : partAt(loop, share);
    const at = part ? readoutAt(part, loop.forecast.is_old) : readoutOf(loop);
    return {
      ...at,
      distance: kilometres(share === null ? loop.metres : share * loop.metres),
      elevation: !heights.length
        ? "unknown"
        : height === null
          ? `${Math.round(bottom)}–${Math.round(top)} m`
          : `${Math.round(height)} m`,
    };
  });
  /** Then there is always a line for them, also at places without. */
  const hasNotes = $derived(readoutOf(loop).notes.length > 0);
  const cells = $derived([
    ["Distance", readout.distance],
    ["Elevation", readout.elevation],
    ["Arrival", readout.arrival],
    ["Rain", readout.rain],
    ["Temp", readout.temperature],
    ["Wind / Gusts", readout.wind],
    ["Sky", readout.sky],
  ]);

  let isUnfolded = $state(true);
  let hasNumbers = $state(false); // On a computer, they come with the full size.
  const isNumbered = $derived(!isSimple && isKnown(parts));
  const size = $derived(dock === "full" && !isNumbered ? "compact" : dock);
  const showsChart = $derived(dock ? size !== "low" : isUnfolded);
  const showsNumbers = $derived(isNumbered && (dock ? size === "full" : isUnfolded && hasNumbers));
  const isShort = $derived(size === "compact");

  function toggleNumbers() {
    if (dock) dock = size === "full" ? "compact" : "full";
    else hasNumbers = !hasNumbers;
  }

  const DOCKS = { low: "Minimize", compact: "Compact", full: "Expand" } as const;
  let pulled = $state<number | null>(null);
  let grabbed = { from: 0, height: 0 };

  function grab(event: PointerEvent & { currentTarget: HTMLElement }) {
    if (!dock || event.button || (event.target as Element).closest("button")) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    grabbed = { from: event.clientY, height: event.currentTarget.parentElement!.offsetHeight };
    pulled = grabbed.height;
  }

  function drag(event: PointerEvent) {
    if (pulled === null) return;
    const wanted = grabbed.height + grabbed.from - event.clientY;
    if (Math.abs(wanted - grabbed.height) < 4) return;
    pulled = Math.max(48, Math.min(wanted, innerHeight * 0.65));
    dock = pulled < 120 ? "low" : pulled < 320 || !isNumbered ? "compact" : "full";
  }

  function letGo() {
    if (size === "full") tall = pulled;
    pulled = null;
  }

  let section: HTMLElement;
  // A small screen has no room for all of it, and the rider asked for the numbers.
  $effect(() => {
    if (size === "full") section.scrollTop = section.scrollHeight;
  });

  let plot = $state<HTMLElement>();
  let before: number | null = null;

  function point(event: PointerEvent) {
    const { left, width } = plot!.getBoundingClientRect();
    share = Math.max(0, Math.min(1, (event.clientX - left) / width));
  }

  /** A finger leaves when it is lifted, and the rider still wants to read. */
  function leave(event: PointerEvent) {
    if (event.pointerType === "mouse") share = null;
  }

  const STEPS = 200;
</script>

<!-- It points where the wind blows to, with north at the top like on the map. -->
{#snippet arrow(from: number)}
  <svg class="arrow" viewBox="0 0 12 12" style:rotate="{from + 180}deg" aria-hidden="true">
    <path d="M6 11V1M2.5 4.5 6 1l3.5 3.5" />
  </svg>
{/snippet}

{#snippet sky(look: NonNullable<Part["sun"]>)}
  <svg class={["sky", look]} viewBox="0 0 16 16" aria-hidden="true">
    {#if look === "sunny" || look === "part_shadow" || look === "mixed"}
      <circle cx="8" cy="8" r="3" />
      <path d="M8 1v2M8 13v2M1 8h2M13 8h2M3 3l1.5 1.5M11.5 11.5 13 13M3 13l1.5-1.5M11.5 4.5 13 3" />
    {/if}
    {#if look === "shadow" || look === "part_shadow"}
      <path class="solid" d="M1 15 7 5l3 4.5L11.5 8 15 15z" />
    {:else if look === "cloudy" || look === "mixed"}
      <path class="cover" d="M4.5 14a3 3 0 0 1 0-6 4 4 0 0 1 7.3 1A2.5 2.5 0 0 1 12 14z" />
    {:else if look === "dark"}
      <path d="M13 10A6 6 0 0 1 6 3a6 6 0 1 0 7 7z" />
    {/if}
  </svg>
{/snippet}

{#snippet numbersButton()}
  {#if isNumbered}
    <button
      type="button"
      class="plus meta-small numbers"
      aria-expanded={showsNumbers}
      onclick={toggleNumbers}
    >
      Weather in numbers
    </button>
  {/if}
{/snippet}

<section
  bind:this={section}
  class={[size, { dock }]}
  style:min-height={pulled === null ? null : 0}
  style:height={pulled !== null
    ? `${pulled}px`
    : size === "full"
      ? tall
        ? `min(${tall}px, 65dvh)`
        : "55dvh"
      : null}
>
  <!-- Dragging is a shortcut. The buttons do the same. -->
  <!-- svelte-ignore a11y_no_static_element_interactions -->
  <div
    class="head"
    onpointerdown={grab}
    onpointermove={drag}
    onpointerup={letGo}
    onpointercancel={letGo}
  >
    {#if dock}
      <i></i>
      <h2 class="meta-small wide">Elevation and weather</h2>
      <p class="brief meta-small">
        {#if size === "low"}
          {[
            ...readout.notes,
            share === null ? readout.elevation : `${readout.distance}, ${readout.elevation}`,
            `Rain ${readout.rain}`,
            `Wind ${readout.wind}`,
          ].join(" · ")}
        {/if}
      </p>
      {#if size !== "low"}{@render numbersButton()}{/if}
      <div class="sizes" role="group" aria-label="Size of the chart">
        {#each Object.entries(DOCKS).filter(([value]) => !isSimple || value !== "full") as [value, name] (value)}
          <button
            type="button"
            title={name}
            aria-label={name}
            aria-pressed={size === value}
            disabled={value === "full" && !isNumbered}
            onclick={() => {
              tall = null;
              dock = value as Dock;
            }}
          >
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d="M4 4h16v16H4z" />
              <path class="solid" d="M4 {{ low: 17, compact: 13, full: 8 }[value]}h16V20H4z" />
            </svg>
          </button>
        {/each}
      </div>
    {:else}
      <h2>
        <button
          type="button"
          class="plus meta-small"
          aria-expanded={isUnfolded}
          onclick={() => (isUnfolded = !isUnfolded)}
        >
          Elevation and weather
        </button>
      </h2>
    {/if}
  </div>
  <!-- Also while the chart is folded away on a phone, for places that are chosen on the map. -->
  {#if size !== "low"}
    <dl class="readout">
      {#each cells as [name, value] (name)}
        <div>
          <dt class="label">{name}</dt>
          <dd class="meta-small">{value}</dd>
        </div>
      {/each}
    </dl>
    {#if hasNotes}<p class="notes meta-small">{readout.notes.join(". ")}</p>{/if}
  {/if}
  {#if showsChart}
    <div class="chart">
      {#if heights.length}
        <div class="axis label">
          <span>{Math.round(top)} m</span><span>{Math.round(bottom)} m</span>
        </div>
      {/if}
      <!-- The field in it does the same with the keyboard. -->
      <!-- svelte-ignore a11y_no_static_element_interactions -->
      <div
        class="plot"
        bind:this={plot}
        onpointerdown={(event) => {
          before = share;
          point(event);
        }}
        onpointercancel={() => (share = before)}
        onmousedown={(event) => event.preventDefault()}
        onpointermove={point}
        onpointerleave={leave}
      >
        {#if heights.length}
          <svg
            viewBox="0 0 {WIDTH} {HEIGHT}"
            preserveAspectRatio="none"
            role="img"
            aria-label="From {Math.round(bottom)} to {Math.round(top)} metres above sea level"
          >
            <polygon points="0,{HEIGHT} {line} {WIDTH},{HEIGHT}" />
            <polyline points={line} stroke={ROUTE} />
          </svg>
        {:else}
          <div class={["none meta-small", { "placeholder pulse": !missing }]}>
            <p class={{ hidden: !missing }} role="status">
              {missing
                ? "The elevation profile isn't available right now. The ride itself isn't affected."
                : "Loading the elevation…"}
            </p>
          </div>
        {/if}
        {#if hasStrip}
          <div class="bars" aria-hidden="true">
            {#each parts as part (part.from_metres)}
              <span
                style:flex-grow={part.to_metres - part.from_metres || 1}
                class={{ missing: !part.is_complete }}
              >
                {#if part.rain}
                  <i style:height="{wetness(part.rain)}%" style:--certain="{certain(part)}%"></i>
                {:else if hasOnlyAChance(part)}<b></b>{/if}
              </span>
            {/each}
          </div>
        {/if}
        {#if hasSun}
          <div class="stretches label" aria-hidden="true">
            {#each suns as sun, i (i)}
              <span>
                {#if sun}{@render sky(sun)}{:else}?{/if}
              </span>
            {/each}
          </div>
        {/if}
        {#if hasWind}
          <div class="stretches label" aria-hidden="true">
            {#each winds as part, i (i)}
              <span>
                {#if !part}?{:else}
                  {#if part.wind}
                    {@render arrow(part.wind_from!)}
                  {/if}{part.wind}
                {/if}
              </span>
            {/each}
          </div>
        {/if}
        <input
          type="range"
          min="0"
          max={STEPS}
          value={Math.round((share ?? 0) * STEPS)}
          aria-label="Place along the ride"
          aria-valuetext={said ? said.join(", ") : "None chosen"}
          oninput={({ currentTarget }) => (share = Number(currentTarget.value) / STEPS)}
          onfocus={() => (share ??= 0)}
          onblur={() => (share = null)}
        />
        {#if share !== null}
          <div class="here" style:left="{share * 100}%">
            {#if height !== null}<i style:--down={1 - level(height)}></i>{/if}
          </div>
        {/if}
      </div>
      <div class="distance label">
        <span>0 km</span>
        {#if hasRange || hasChances || hasShadow || hasWind}
          <p class="key">
            {#if hasRange}
              <span>
                <i></i>{isShort
                  ? "Depends on place and time"
                  : "Rain that depends on place and time"}
              </span>
            {/if}
            {#if hasChances}
              <span><b></b>{isShort ? "" : "0.0 mm/h, but "}{SOME_CHANCE}% chance or more</span>
            {/if}
            {#if hasShadow}
              <span>
                {@render sky("shadow")}Mountain shadow{isShort
                  ? ""
                  : ", without trees and buildings"}
              </span>
            {/if}
            {#if hasWind}
              <span>
                {@render arrow(270)}{isShort ? "Wind" : "Strongest wind"} in km/h, north up
              </span>
            {/if}
          </p>
        {/if}
        <span>{kilometres(loop.metres)}</span>
      </div>
    </div>
  {/if}
  {#if !dock && isUnfolded}{@render numbersButton()}{/if}
  <div class="table" hidden={!showsNumbers}>
    {#if isNumbered}<WeatherNumbers {loop} bind:share />{/if}
  </div>
</section>

<style>
  section {
    --high: 5rem;

    container-type: inline-size;
    padding: 0 var(--gutter);
  }

  .dock {
    display: flex;
    flex-direction: column;
    overflow: hidden;
  }

  .compact {
    --high: 3.75rem;

    min-height: var(--chart-compact); /* The same for every ride. Set around it. */
    padding-bottom: var(--space-2);
  }

  .dock > * {
    flex: none;
  }

  /* On a small screen, the numbers are below the chart. */
  .full.dock {
    overflow-y: auto;
  }

  .full.dock .head {
    position: sticky;
    z-index: 1;
    top: 0;
    background: var(--canvas);
  }

  .head {
    position: relative;
    display: flex;
    align-items: center;
    gap: var(--space-3);
  }

  .dock .head {
    height: 3rem;
    cursor: ns-resize;
    touch-action: none;
    user-select: none;
  }

  .head > i {
    position: absolute;
    top: 0.25rem;
    left: calc(50% - 1.25rem);
    width: 2.5rem;
    height: 4px;
    border-radius: 2px;
    background: var(--border);
  }

  h2 {
    flex: none;
  }

  .brief {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    color: var(--ink-muted);
    font-variant-numeric: tabular-nums;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .dock .numbers {
    flex: none;
    width: auto;
  }

  .sizes {
    display: flex;
    margin-right: calc(-1 * var(--space-3));
  }

  .sizes button {
    display: grid;
    place-items: center;
    width: var(--control-height);
    height: var(--control-height);
    padding: 0;
    border: 0;
    background: none;
    color: var(--ink-muted);
    cursor: pointer;
  }

  .sizes button:focus-visible {
    outline-offset: -4px;
  }

  .sizes button[aria-pressed="true"] {
    color: var(--ink);
  }

  .sizes button:disabled {
    color: var(--hairline);
    cursor: default;
  }

  .sizes svg {
    width: 1.25rem;
    fill: none;
    stroke: currentColor;
    stroke-width: 1.5;
  }

  .sizes [aria-pressed="true"] svg {
    stroke-width: 2.5;
  }

  .sizes .solid {
    fill: currentColor;
  }

  /* Fixed columns, so that nothing moves while the rider looks along the way. */
  .readout {
    display: grid;
    grid-template-columns: repeat(12, minmax(0, 1fr));
    gap: 0.25rem 0;
    margin: 0 0 var(--space-2);
    font-variant-numeric: tabular-nums;
  }

  .readout div {
    grid-column: span 4;
    min-width: 0;
    padding-left: var(--space-2);
    border-left: 1px solid var(--hairline);
  }

  .readout div:is(:nth-child(4), :nth-child(6)) {
    grid-column: span 7;
  }

  .readout div:is(:nth-child(5), :nth-child(7)) {
    grid-column: span 5;
  }

  .readout div:is(:nth-child(1), :nth-child(4), :nth-child(6)) {
    padding-left: 0;
    border: 0;
  }

  .readout dt {
    font-size: 0.75rem;
    letter-spacing: 0.04em;
    text-transform: uppercase;
  }

  .readout dd {
    margin: 0;
  }

  .notes {
    min-height: 1lh;
    margin-bottom: var(--space-2);
  }

  .table {
    min-height: 0;
  }

  .full .table:not([hidden]) {
    --numbers-height: 100%;

    display: flex;
    flex: 1;
    flex-direction: column;
    min-height: 11rem;
    padding-block: var(--space-2);
  }

  .label {
    color: var(--ink-muted);
  }

  .chart {
    display: grid;
    grid-template-columns: var(--chart-axis) minmax(0, 1fr);
    gap: 0.25rem var(--space-2);
  }

  .axis,
  .distance {
    display: flex;
    justify-content: space-between;
    font-variant-numeric: tabular-nums;
  }

  .axis {
    flex-direction: column;
    height: var(--high);
    text-align: right;
  }

  .plot,
  .distance {
    grid-column: 2;
  }

  .plot {
    position: relative;
    cursor: crosshair;
    touch-action: pan-y; /* Sideways it follows the finger. */
    user-select: none;
  }

  /* The same height, so the map keeps its size and the whole ride stays in sight. */
  .none {
    min-height: var(--high);
  }

  .plot > svg {
    display: block;
    width: 100%;
    height: var(--high);
    border-bottom: 1px solid var(--border);
    overflow: visible;
  }

  polygon {
    fill: var(--canvas-soft);
  }

  polyline {
    fill: none;
    stroke-width: 2;
    stroke-linejoin: round;
    vector-effect: non-scaling-stroke;
  }

  .bars {
    display: flex;
    height: calc(var(--high) / 3);
    border-bottom: 1px solid var(--border);
  }

  .bars span {
    display: flex;
    flex-basis: 0;
    align-items: end;
  }

  .bars i,
  .bars b {
    width: 100%;
  }

  .bars i,
  .key i {
    border-top: 2px solid var(--chart-blue);
    background: linear-gradient(
      to top,
      var(--chart-blue) var(--certain, 0%),
      color-mix(in srgb, var(--chart-blue) 30%, transparent) 0
    );
  }

  .bars b,
  .key b {
    border-bottom: 3px dotted var(--chart-blue);
  }

  .distance {
    flex-wrap: wrap;
  }

  .key {
    display: flex;
    flex-wrap: wrap;
    order: 1; /* Below the two ends */
    width: 100%;
    gap: 0 var(--space-3);
  }

  /* On a phone, only a screen reader needs the title. */
  @container (width < 32rem) {
    .wide {
      position: absolute;
      clip-path: inset(50%);
    }

    .sizes {
      margin-left: auto;
    }
  }

  @container (width >= 32rem) {
    .readout div:nth-child(1) {
      grid-column: span 3;
    }

    .readout div:nth-child(2) {
      grid-column: span 4;
    }

    .readout div:nth-child(3) {
      grid-column: span 5;
    }

    .readout div:is(:nth-child(4), :nth-child(6)) {
      grid-column: span 4;
    }

    .readout div:is(:nth-child(5), :nth-child(7)) {
      grid-column: span 2;
    }

    .readout div:nth-child(6) {
      padding-left: var(--space-2);
      border-left: 1px solid var(--hairline);
    }
  }

  @container (width >= 48rem) {
    .readout {
      grid-template-columns: 4.25rem 6.25rem 6.5rem 11.5rem 6.25rem 9.75rem minmax(0, 1fr);
    }

    .readout div:nth-child(n) {
      grid-column: auto;
    }

    .readout div:nth-child(4) {
      padding-left: var(--space-2);
      border-left: 1px solid var(--hairline);
    }

    /* Between the two ends */
    .compact .key {
      order: 0;
      width: auto;
    }
  }

  .key span {
    display: flex;
    align-items: center;
    gap: var(--space-2);
  }

  .key :is(i, b) {
    flex: none;
    width: 1rem;
  }

  .key i {
    height: 0.75rem;
  }

  .stretches {
    display: grid;
    grid-template-columns: repeat(6, 1fr);
    padding-top: 0.25rem;
    font-variant-numeric: tabular-nums;
  }

  .stretches span {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 0.25rem;
  }

  .sky,
  .arrow {
    flex: none;
    width: 0.875rem;
    height: 0.875rem;
    fill: none;
    stroke: var(--ink);
    stroke-width: 1.5;
  }

  .stretches .sky,
  .key .sky {
    width: 1.125rem;
    height: 1.125rem;
  }

  .sky .solid {
    fill: var(--ink);
  }

  .sky .cover {
    fill: var(--canvas);
  }

  /* Never looks like a dry stretch. */
  .missing {
    background: repeating-linear-gradient(135deg, var(--border) 0 1px, transparent 1px 5px);
  }

  input {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    margin: 0;
    opacity: 0;
    pointer-events: none;
  }

  .plot:has(:focus-visible) {
    outline: 2px solid var(--accent);
    outline-offset: 3px;
  }

  .here {
    position: absolute;
    top: 0;
    bottom: 0;
    border-left: 1px dashed var(--ink);
    pointer-events: none;
  }

  .here i {
    position: absolute;
    top: calc(var(--down) * var(--high));
    width: 0.75rem;
    height: 0.75rem;
    border: 2px solid var(--ink);
    border-radius: 50%;
    background: var(--canvas);
    translate: calc(-50% - 0.5px) -50%;
  }
</style>
