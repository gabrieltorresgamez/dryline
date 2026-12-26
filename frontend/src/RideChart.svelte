<script lang="ts">
  import type { Loop, Part } from "./api";
  import { kilometres } from "./format";
  import { heightProfile, type Height } from "./swisstopo";
  import {
    chanceOf,
    clock,
    conditions,
    hasOnlyAChance,
    isKnown,
    mostRain,
    SOME_CHANCE,
    sunAlong,
    windAlong,
    windOf,
  } from "./weather";
  import WeatherNumbers from "./WeatherNumbers.svelte";

  let {
    loop,
    share = $bindable(),
    onheights,
  }: {
    loop: Loop;
    /** The place that the rider looks at, from 0 at the start to 1 at the end. */
    share: number | null;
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
    const part = parts.find(({ to_metres: end }) => metres <= end) ?? parts.at(-1);
    return [
      kilometres(metres),
      height === null ? "height unknown" : `${Math.round(height)} m`,
      ...(part ? conditions(part, loop.forecast.is_old) : ["weather unknown"]),
    ];
  });

  let isUnfolded = $state(true);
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

<section>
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
  <!-- Also while the chart is folded away, for places that are chosen on the map. -->
  <p class="said meta-small">
    {#if said}
      {#each said as one (one)}<span>{one}</span>{/each}
    {:else if wettest}Rain along the way, {mostRain(parts)}
    {:else if isKnown(parts) && !loop.forecast.has_gaps}
      No rain along the way{loop.forecast.is_old ? " in the old forecast" : ""}, {chanceOf(parts)}
    {:else}Rain along the way, {isKnown(parts) ? "not fully known" : "unknown"}{/if}
  </p>
  {#if isUnfolded}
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
            <polyline points={line} />
          </svg>
        {:else}
          <p class="none meta-small" role="status">
            {missing
              ? "The elevation profile isn't available right now. The loop itself isn't affected."
              : "Loading the elevation…"}
          </p>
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
            {#if height !== null}<i style:top="{(1 - level(height)) * 5}rem"></i>{/if}
          </div>
        {/if}
      </div>
      <div class="distance label">
        <span>
          0 km{#if parts.length}, {clock(parts[0]!.earliest)}{/if}
        </span>
        <span>
          {kilometres(loop.metres)}{#if parts.length}, {clock(parts.at(-1)!.latest)}{/if}
        </span>
      </div>
      {#if hasRange || hasChances || hasShadow || hasWind}
        <p class="key label">
          {#if hasRange}<span><i></i>Rain that depends on place and time</span>{/if}
          {#if hasChances}
            <span><b></b>0.0 mm/h, but {SOME_CHANCE}% chance or more</span>
          {/if}
          {#if hasShadow}
            <span>{@render sky("shadow")}Mountain shadow, without trees and buildings</span>
          {/if}
          {#if hasWind}<span>{@render arrow(270)}Strongest wind in km/h, north up</span>{/if}
        </p>
      {/if}
    </div>
    <WeatherNumbers {loop} />
  {/if}
</section>

<style>
  section {
    padding: 0 var(--gutter);
  }

  .label {
    color: var(--ink-muted);
  }

  /* Room for all lines, so nothing jumps while the rider looks along the way. */
  .said {
    display: flex;
    flex-wrap: wrap;
    align-content: start;
    gap: 0 var(--space-3);
    min-height: 2lh;
    margin-bottom: var(--space-2);
    font-variant-numeric: tabular-nums;
  }

  @media (width < 40rem) {
    .said {
      min-height: 5lh;
    }
  }

  .chart {
    display: grid;
    grid-template-columns: var(--chart-axis) 1fr;
    gap: var(--space-2);
  }

  .axis,
  .distance {
    display: flex;
    justify-content: space-between;
    font-variant-numeric: tabular-nums;
  }

  .axis {
    flex-direction: column;
    height: 5rem;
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
    min-height: 5rem;
  }

  .plot > svg {
    display: block;
    width: 100%;
    height: 5rem;
    border-bottom: 1px solid var(--border);
    overflow: visible;
  }

  polygon {
    fill: var(--canvas-soft);
  }

  polyline {
    fill: none;
    stroke: var(--ink);
    stroke-width: 1.5;
    stroke-linejoin: round;
    vector-effect: non-scaling-stroke;
  }

  .bars {
    display: flex;
    height: 2rem;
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

  .key {
    display: flex;
    flex-wrap: wrap;
    grid-column: 2;
    gap: 0 var(--space-3);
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
    padding-top: 0.375rem;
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
    width: 0.75rem;
    height: 0.75rem;
    border: 2px solid var(--ink);
    border-radius: 50%;
    background: var(--canvas);
    translate: calc(-50% - 0.5px) -50%;
  }
</style>
