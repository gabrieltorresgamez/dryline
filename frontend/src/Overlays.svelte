<script lang="ts">
  import type { RadarImage, RainPicture } from "./api";
  import { darkRain, mapTheme } from "./darkmap.svelte";
  import { dayName, swissDate } from "./format";
  import Rain from "./Rain.svelte";
  import Shadows, { type Shadows as ShadowPicture, type Shown } from "./Shadows.svelte";
  import { clock } from "./weather";

  let {
    rain = $bindable(),
    shadows = $bindable(),
    arrival,
    ride,
  }: {
    rain: RainPicture | null;
    shadows: ShadowPicture | null;
    /** In ms, at the place that the rider points at. null: they don't, so the time is now. */
    arrival: number | null;
    /** From when to when the ride lasts, in ms */
    ride: { from: number; to: number } | null;
  } = $props();

  const STEP = 5 * 60_000; // The sun moves about 1 degree.

  let now = $state(Date.now());
  const wanted = $derived({
    time: Math.round((arrival ?? now) / STEP) * STEP,
    isArrival: arrival !== null,
  });
  /** The shadows can be a moment behind the rider. The rain waits, so that one time is right. */
  let shown = $state.raw<Shown | null>(null);
  const { time, isArrival } = $derived(shown ?? wanted);

  let rainTold = $state("");
  let steps = $state.raw<RadarImage["steps"]>([]);
  let shadowsTold = $state("");

  const ended = (text: string) => (text.endsWith("…") ? text : `${text}.`);

  $effect(() => {
    const timer = setInterval(() => (now = Date.now()), 60_000);
    return () => clearInterval(timer);
  });
</script>

<!-- The page may have slept for hours. -->
<svelte:document onvisibilitychange={() => (now = Date.now())} />

<Rain bind:picture={rain} bind:told={rainTold} bind:steps {time} {isArrival} {ride} />
<Shadows bind:shadows bind:shown bind:told={shadowsTold} {wanted} />

<div class="card meta-small" hidden={!rainTold && !shadowsTold}>
  <p>
    <strong>
      {isArrival ? "Arrival around" : "Now,"}
      {clock(new Date(time).toISOString())}{isArrival ? `, ${dayName(swissDate(time))}` : ""}.
    </strong>
  </p>
  <!-- While the rider moves along the way, it would never stop talking. -->
  <div role={isArrival ? undefined : "status"}>
    {#if rainTold}<p>Rain: {ended(rainTold)}</p>{/if}
    {#if shadowsTold}<p>Shadows: {ended(shadowsTold)}</p>{/if}
  </div>
  {#if rainTold && steps.length}
    <ul class="label">
      <li>mm/h</li>
      {#each steps as { from, colour } (from)}
        <li>
          <i style:background={mapTheme.isDark ? darkRain(colour) : colour}></i><span class="data">
            {from}
          </span>
        </li>
      {/each}
    </ul>
    <p class="label">
      <i class="missing"></i> Unknown. Source:
      <a href="https://www.meteoswiss.admin.ch">MeteoSwiss</a>
    </p>
  {/if}
</div>

<style>
  /* Below all the switches. */
  .card {
    order: 1;
    width: min(100%, 22rem);
    margin-right: calc(100% - min(100%, 22rem)); /* Otherwise it would fill a gap beside them. */
    padding: var(--space-2) var(--space-3);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    background: var(--canvas);
  }

  /* On a low screen, the handle of the panel is in front of it. */
  @media (width >= 40rem) and (height <= 30rem) {
    .card {
      padding-left: var(--space-6);
    }
  }

  ul {
    display: flex;
    flex-wrap: wrap;
    gap: 0 0.4rem;
    margin: 0.25rem 0 0;
    padding: 0;
    list-style: none;
  }

  li {
    display: flex;
    gap: 0.2rem;
    align-items: center;
  }

  i {
    display: inline-block;
    width: 0.8rem;
    height: 0.8rem;
    border: 1px solid var(--border);
  }

  .missing {
    background: repeating-linear-gradient(135deg, var(--border) 0 2px, transparent 2px 5px);
  }
</style>
