<script lang="ts">
  import { tick } from "svelte";
  import {
    ApiError,
    findLoops,
    hostNotices,
    type Loop,
    type Ride,
    type Start,
    type Suggestions,
  } from "./api";
  import ElevationProfile from "./ElevationProfile.svelte";
  import { dayName } from "./format";
  import LoopList from "./LoopList.svelte";
  import RideForm from "./RideForm.svelte";
  import RideMap from "./RideMap.svelte";
  import ThemeSelect from "./ThemeSelect.svelte";
  import { aged } from "./weather";
  import WeatherAlong from "./WeatherAlong.svelte";

  let start = $state<Start | null>(null);
  let ride = $state<Ride | null>(null);
  let found = $state.raw<Suggestions | null>(null);
  let selected = $state.raw<Loop | null>(null);
  let editing = $state(true);
  let busy = $state(false);
  let problem = $state("");

  async function find(asked: Ride) {
    busy = true;
    problem = "";
    try {
      found = aged(await findLoops(asked), Date.now());
      ride = asked;
      selected = found.loops[0] ?? null;
      editing = false;
      await tick();
      document.getElementById("loops-title")?.focus();
    } catch (error) {
      problem = error instanceof ApiError ? error.message : "Something went wrong. Try again.";
      busy = false;
      await tick();
      document.getElementById(editing ? "find" : "show-unknown")?.focus(); // It lost the focus while it was disabled.
    } finally {
      busy = false;
    }
  }

  /** A forecast can get old while the page stays open. */
  function age() {
    if (!found) return;
    const now = aged(found, Date.now());
    if (now === found) return;
    found = now;
    selected = now.loops.find((loop) => loop.id === selected?.id) ?? null;
  }

  $effect(() => {
    const timer = setInterval(age, 60_000);
    return () => clearInterval(timer);
  });

  async function change() {
    editing = true;
    found = null;
    selected = null;
    await tick();
    document.getElementById("ride")?.focus();
  }

  function pick(position: [number, number]) {
    // While loops are shown, a tap would throw them away by accident.
    if (busy || !editing) return;
    start = { name: "Position on the map", position };
  }
</script>

<svelte:document onvisibilitychange={age} />

<header>
  <a class="wordmark" href="/" aria-label="Dryline">DRYLINE<span>.</span></a>
  <ThemeSelect />
</header>

<main>
  <h1 class="hidden">Find a motorcycle loop that fits your day</h1>
  <div class="panel">
    <!-- Hidden instead of removed, so your entries stay. -->
    <div hidden={!editing}>
      <RideForm bind:start bind:problem {busy} onsubmit={find} />
    </div>
    {#if !editing && ride && found}
      <div class="summary">
        <p class="meta-small">
          <strong>{ride.start.name}</strong><br />
          {dayName(ride.date)}, {ride.leave} to {ride.back}
        </p>
        <button type="button" class="control" onclick={change}>Change</button>
      </div>
      <LoopList
        {ride}
        {found}
        {busy}
        onunknown={() => ride && find({ ...ride, includeUnknown: true })}
        bind:selected
      />
      {#if problem}<p class="problem" role="alert">{problem}</p>{/if}
    {/if}
  </div>
  <div class="view">
    <div class="map">
      <RideMap
        start={ride && !editing ? ride.start : start}
        loops={found?.loops ?? []}
        {selected}
        onpick={pick}
      />
    </div>
    {#if selected}
      <ElevationProfile loop={selected} />
      <WeatherAlong loop={selected} />
    {/if}
  </div>
</main>

<footer class="meta-small">
  <p>
    Dryline is a planning aid. Road signs and actual conditions come first. Don't use it while
    riding.
  </p>
  <p>
    Map, addresses, and heights: <a href="https://www.swisstopo.admin.ch">© swisstopo</a>. Your
    browser loads them from there. Roads:
    <a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a>. Loops:
    Dryline contributors,
    <a href="https://creativecommons.org/licenses/by-sa/4.0/">CC BY-SA 4.0</a>.
  </p>
  <p>
    <a href="/api/source">Source code</a> (AGPL-3.0)
    {#await hostNotices() then { legal_url, privacy_url }}
      {#if legal_url}· <a href={legal_url}>Legal notice</a>{/if}
      {#if privacy_url}· <a href={privacy_url}>Privacy</a>{/if}
    {/await}
  </p>
</footer>

<style>
  header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: var(--space-3) var(--gutter);
    border-bottom: 1px solid var(--hairline);
  }

  .wordmark {
    display: flex;
    align-items: center;
    height: var(--control-height);
    color: var(--ink);
    text-decoration: none;
  }

  .wordmark span {
    color: var(--accent);
  }

  .panel {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    align-content: start;
    gap: var(--space-6);
    padding: var(--space-6) var(--gutter);
  }

  .summary {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-3);
  }

  .summary p {
    min-width: 0;
    overflow-wrap: anywhere;
  }

  .map {
    height: 60svh;
    min-height: 18rem;
  }

  footer {
    display: grid;
    gap: var(--space-2);
    padding: var(--space-5) var(--gutter);
    border-top: 1px solid var(--hairline);
    color: var(--ink-muted);
  }

  @media (min-width: 60rem) {
    main {
      display: grid;
      grid-template-columns: 26rem minmax(0, 1fr);
    }

    .panel {
      padding-inline: var(--space-8);
    }

    .view {
      position: sticky;
      top: 0;
      display: flex;
      flex-direction: column;
      height: calc(100svh - 4.5rem);
      border-left: 1px solid var(--hairline);
    }

    .map {
      flex: 1;
      height: auto;
      min-height: 0;
    }
  }
</style>
