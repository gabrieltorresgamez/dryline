<script lang="ts">
  import { getContext, onDestroy, tick } from "svelte";
  import { follow } from "./along";
  import {
    ApiError,
    type Limits,
    type Loop,
    message,
    type Position,
    type Suggestions,
  } from "./api";
  import CardMap from "./CardMap.svelte";
  import ClosedRoads, { isListMissing } from "./ClosedRoads.svelte";
  import Dangers from "./Dangers.svelte";
  import Export from "./Export.svelte";
  import { duration, longDate, swissDate } from "./format";
  import GoogleMaps from "./GoogleMaps.svelte";
  import type { MapAccess } from "./PlaceField.svelte";
  import Measured from "./Measured.svelte";
  import Sources from "./Sources.svelte";
  import {
    headline,
    isTrouble,
    LATER,
    PLAN,
    planned,
    type Trip,
    waysOn,
    whatsNext,
    whereAmI,
  } from "./trip";
  import Warning from "./Warning.svelte";
  import { warnings } from "./warnings";
  import { clock, dayAndClock, isOld, outlook } from "./weather";

  let {
    trip,
    limits,
    found = $bindable(),
    selected = $bindable(),
    here = $bindable(),
    covered = $bindable(),
    onback,
    onlost,
  }: {
    trip: Trip;
    limits: Limits;
    /** The ways to go on after a check, and the ride as it was planned before. */
    found: Suggestions;
    /** The chosen way. */
    selected: Loop;
    /** Where the rider is, or should be by the plan. */
    here: Position | null;
    /** The height of the bar at the end, in px. */
    covered: number;
    onback: () => void;
    /** Without a location, the next tap on the map tells it (FR38). null: not needed any more. */
    onlost: (next: ((place: Position) => void) | null) => void;
  } = $props();

  const map = getContext<MapAccess>("map");
  /** When the ways were found. null: there was no check yet. */
  let checked = $state<string | null>(null);
  let isChecking = $state(false);
  let isLost = $state(false);
  /** For screen readers, if the focus is elsewhere. */
  let news = $state("");
  let problem = $state<{ title: string; text: string } | null>(null);
  /** The id of the way that the rider wants to open in the navigation. */
  let taken = $state("");
  /** Counts what replaces the screen, so that it fades in. */
  let screen = $state(0);
  let section = $state<HTMLElement>();
  let title = $state<HTMLElement>();
  let bar = $state<HTMLElement>();
  let search = new AbortController();
  onDestroy(() => {
    search.abort();
    onlost(null);
  });

  const opened = Date.now();
  const from = $derived(checked ? 0 : planned(trip.loop, opened));
  $effect.pre(() => {
    if (!checked) here = follow(trip.loop.line).placeAt(from / trip.loop.metres);
  });

  /** Without an answer, there is no list to choose from, and only what leaves now can be opened. */
  function chooseNow() {
    if (found.detour && isLater(selected)) selected = plan;
  }

  const EXPIRES = 15 * 60_000;
  /** An answer is for leaving at the time of the check, not after a long lunch (QR18). */
  async function expire() {
    if (!checked || problem || isChecking || Date.now() - Date.parse(checked) < EXPIRES) return;
    if (document.querySelector("dialog[open]")) return; // It would close. The next minute is fine.
    problem = {
      title: "Check again before you go on",
      text: `The answer from ${clock(checked)} was for leaving then. Below is what Dryline knew before.`,
    };
    isLost = false;
    chooseNow();
    news = problem.title;
    const hadFocus = section?.contains(document.activeElement);
    await tick();
    // What had it can be gone. Without scrolling, because the rider may be reading.
    if (hadFocus && !section?.contains(document.activeElement))
      title?.focus({ preventScroll: true });
  }
  $effect(() => {
    const timer = setInterval(expire, 60_000);
    return () => clearInterval(timer);
  });

  /** The place is read once for each check, and never followed. */
  async function check(place?: Position, isOut = false) {
    if (isChecking) return;
    const current = (search = new AbortController());
    onlost(null);
    isChecking = true;
    news = "";
    let next: Position;
    try {
      next = place ?? (await whereAmI());
    } catch {
      if (current.signal.aborted) return;
      isLost = true;
      problem = {
        title: "Your location isn't available",
        text: "Tap the map where you are. Or allow your location for this page, and try again.",
      };
      onlost((place) => void check(place));
      return show();
    }
    try {
      const answer = await waysOn(trip, limits, next, current.signal, isOut);
      if (current.signal.aborted) return;
      found = answer;
      selected = answer.loops[0]!;
      here = next;
      checked = new Date().toISOString();
      isLost = false;
      problem = null;
      taken = "";
    } catch (error) {
      if (current.signal.aborted) return;
      isLost = false;
      const isOffline = !(error instanceof ApiError) || !error.status;
      problem = {
        title: isOffline
          ? "No connection, so the weather isn't known"
          : "The check didn't work, so the weather isn't known",
        text: `${message(error)} Below is what Dryline knew before.`,
      };
    }
    await show();
  }

  async function show() {
    if (problem) chooseNow();
    isChecking = false;
    screen++;
    await tick();
    title?.focus({ preventScroll: true });
    title?.scrollIntoView({ block: "start" });
  }

  const plan = $derived(found.loops.find(({ id }) => id === PLAN) ?? selected);
  const ways = $derived(checked && !problem ? found.loops : []);
  const hasChoice = $derived(ways.length > 1);
  /** Then nothing else is worth doing. */
  const isStale = $derived(!hasChoice && isOld(plan.forecast));
  const next = $derived(whatsNext(selected, from, trip.own.end?.name ?? "Home"));
  const coming = $derived(next.find(({ about }) => about.length));

  /** Why the planned way is closed, and since when somebody knows it (FR61). */
  const banned = $derived(checked && !problem && found.detour ? plan.closed_on_plan?.ban : null);
  const isBad = $derived(!!found.detour || isTrouble(plan));
  /** Beside good news only. Otherwise the warning below is enough. */
  const doubt = $derived.by(() => {
    if (isBad) return "";
    if (found.closures_old) return ", but the list of closed roads is old";
    return isListMissing(found) ? ", but closed roads aren't known" : "";
  });
  const heading = $derived.by(() => {
    if (problem) return problem.title;
    if (!checked) return "Check the weather before you go on";
    return found.detour ?? headline(plan, !trip.own.end) + doubt;
  });
  const said = $derived.by(() => {
    if (problem) return problem.text;
    if (!checked) {
      if (Date.parse(trip.loop.forecast.departure) > opened)
        return `By your plan, you leave at ${clock(trip.loop.forecast.departure)}.`;
      return coming?.time ? `By your plan, ${coming.name} comes next, around ${coming.time}.` : "";
    }
    if (!isBad)
      return `${outlook(plan).replace(/^Dry all the way, (?:with |but )?(.)/, (_, first) => first.toUpperCase())}${doubt ? "" : " Stay on your ride."}`;
    if (isStale && !found.detour) return "Check again for a newer one.";
    const missing = found.is_partial ? " Not all other ways could be checked." : "";
    const unknown = found.avoids_unknown
      ? " Ways over passes with an unknown status are left out."
      : "";
    if (found.detour)
      return `${hasChoice ? "These ways go around it. Load one" : "This way goes around it. Load it"} into your navigation, which can still lead to the closed road.${missing}${unknown}`;
    return `${hasChoice ? "There is something better than riding on as planned now." : "Dryline found nothing better than riding on as planned now."}${missing}${unknown}`;
  });

  const isShorter = (way: Loop) => way.riding_seconds < plan.riding_seconds - 60;
  /** The best time to leave can be later for the other ways too. */
  const isLater = ({ forecast }: Loop) =>
    Date.parse(forecast.departure) - Date.parse(checked!) > 10 * 60_000;
  function nameOf(way: Loop): string {
    if (way.id === PLAN) return found.detour ? "The way around" : "As planned";
    const leave = clock(way.forecast.departure);
    if (way.id === LATER && found.detour) return `The way around, leaving at ${leave}`;
    if (way.id === LATER) return `Wait until ${leave}`;
    const name = way.id === "direct" ? "the direct way" : way.name.replace(/^Way /, "");
    const what = isShorter(way) ? `Shorter, ${name}` : way.name;
    return isLater(way) ? `${what}, leaving at ${leave}` : what;
  }
  const choice = $derived.by(() => {
    if (selected.id === PLAN) return found.detour ? "Take the way around" : "Go on as planned";
    return isShorter(selected) ? "Take the shorter way" : "Take the other way";
  });

  const isUnsure = $derived(!checked || !!problem || (isStale && !found.detour));
  /** Known from before, and better than riding to a closed road, also without a network. */
  const hasWayAround = $derived(!!problem && !!found.detour);
  const action = $derived.by(() => {
    if (isChecking) return "Checking…";
    if (isLost && map.isApart) return "Show the map";
    if (problem) return "Try again";
    return checked ? "Check again" : "Check from here";
  });

  async function take() {
    taken = selected.id;
    await tick();
    bar?.querySelector("button")?.focus(); // The one before is gone.
  }

  async function takeBack() {
    taken = "";
    await tick();
    bar?.querySelector("button")?.focus();
  }

  const forecast = $derived.by(() => {
    const { fetched } = selected.forecast;
    if (!fetched) return "No forecast";
    const isToday = swissDate(Date.parse(fetched)) === swissDate();
    return `Forecast from ${isToday ? clock(fetched) : dayAndClock(fetched)}`;
  });
</script>

<svelte:document onvisibilitychange={expire} />

<section aria-labelledby="trip-title" aria-busy={isChecking} bind:this={section}>
  <div class="head">
    <button type="button" class="control back" onclick={onback}>
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19 12H5m6-6-6 6 6 6" /></svg>
      Whole ride
    </button>
    <!-- New each time, because a text that gets another length moves. -->
    {#key isChecking}
      <p class="meta-small">
        {isChecking ? "Checking…" : checked ? `Checked at ${clock(checked)}` : forecast}
      </p>
    {/key}
    <button
      type="button"
      class="control again"
      aria-label="Check again"
      title="Check again"
      aria-disabled={isChecking}
      onclick={() => check()}
    >
      <svg viewBox="0 0 24 24" aria-hidden="true" class={{ turning: isChecking }}>
        <path d="M20 12a8 8 0 1 1-2.3-5.7L20 8.5M20 4v4.5h-4.5" />
      </svg>
    </button>
  </div>
  <p class="hidden" role="status">
    {isChecking ? "Checking the weather from where you are…" : news}
  </p>

  {#key screen}
    <div class={["content", { fades: screen }]}>
      <div class="answer">
        <h2 id="trip-title" tabindex="-1" bind:this={title}>{heading}</h2>
        {#if said}<p>{said}</p>{/if}
        {#if banned}
          <p class="meta-small">
            As of {longDate(banned.date)}, <a href={banned.source}>source for the ban</a>.
          </p>
        {/if}
        {#if checked && !problem && found.skipped}
          <p>
            By your plan, {found.skipped === 1
              ? "1 stop is already behind you, so it is"
              : `${found.skipped} stops are already behind you, so they are`} left out.
          </p>
          <button type="button" class="control" onclick={() => check(here!, true)}>
            {found.skipped === 1 ? "It is still ahead" : "They are still ahead"}
          </button>
        {/if}
      </div>

      {#if hasChoice}
        <fieldset>
          <legend>How do you want to go on?</legend>
          {#each ways as way (way.id)}
            <label>
              <input
                type="radio"
                name="way"
                checked={way.id === selected.id}
                onchange={() => {
                  selected = way;
                  taken = "";
                }}
              />
              <span class="row">
                <span class="name">{nameOf(way)}</span>
                <span class="time">
                  {trip.own.end ? "there" : "home"} <b class="data">{clock(way.forecast.back)}</b>
                </span>
              </span>
              <span class="meta-small">
                {outlook(way, true)}
                <span class="whole">
                  <Measured text="{duration(way.riding_seconds)} of riding." />
                </span>
              </span>
              <Dangers loop={way} />
            </label>
          {/each}
        </fieldset>
      {/if}
      {#if !checked || problem}<div><Dangers loop={selected} /></div>{/if}
      <div class="warnings">
        {#if problem && checked && found.detour}
          <Warning title="Closed road">
            {found.detour}, as of the check at {clock(checked)}. The way below goes around it.
          </Warning>
        {/if}
        {#if checked && !problem && !hasChoice}
          {#each warnings(selected) as warning (warning.title)}
            <Warning title={warning.title}>{warning.text}</Warning>
          {/each}
        {/if}
        <ClosedRoads {found} />
      </div>

      <div class="where">
        {#if map.isApart}
          <button type="button" class="picture" aria-label="Open the map" onclick={map.open}>
            <CardMap
              line={selected.line}
              others={ways.filter((way) => way.id !== selected.id).map((way) => way.line)}
              {here}
              height={220}
            />
          </button>
        {/if}
        <p class="meta-small">
          {checked
            ? `You, at ${clock(checked)}. Dryline doesn't follow you.`
            : `The place at ${clock(new Date(opened).toISOString())} by your plan, not measured.`}
          {#if map.isApart}
            Map <a href="https://www.swisstopo.admin.ch">© swisstopo</a>, route
            <a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a>
          {/if}
        </p>
      </div>

      <section aria-labelledby="next-title">
        <h3 id="next-title">What's next</h3>
        <ol>
          {#each next as { time, name, about }, i (i)}
            <li>
              <b class="data">{time ?? "–"}</b>
              <div>
                <span class="name">{name}</span>
                {#each about.filter(Boolean) as one, i (i)}<span class="meta-small">
                    {one}
                  </span>{/each}
              </div>
            </li>
          {/each}
        </ol>
      </section>
      <Sources {found} loops={[selected]} />
    </div>
  {/key}

  <div class="bar" bind:this={bar} bind:offsetHeight={covered}>
    {#if isUnsure && !(hasWayAround && taken === selected.id)}
      <button
        type="button"
        class="primary"
        aria-disabled={isChecking}
        onclick={() => (isLost && map.isApart && !isChecking ? map.open() : check())}
      >
        {#key action}<span>{action}</span>{/key}
      </button>
      {#if hasWayAround}
        <button type="button" class="quiet" onclick={take}>{choice}</button>
      {/if}
    {:else if isLater(selected)}
      <p>Check again before you leave at {clock(selected.forecast.departure)}.</p>
    {:else if taken !== selected.id}
      <!-- If all is well, riding on is the main thing. -->
      <button type="button" class={isBad ? "primary" : "control"} onclick={take}>
        {isBad ? choice : "Open in navigation"}
      </button>
    {:else}
      <p>Open it in your navigation:</p>
      <div class="open">
        <Export
          loop={selected}
          date={swissDate()}
          way={`From where you were to ${trip.own.end?.name ?? trip.start.name}`}
          isFromLoop={trip.own.waypoints.some((stop) => stop.isPublic)}
        />
        <GoogleMaps loop={selected} roads={trip.roads} canShare={false} />
      </div>
      {#if hasChoice}
        <button type="button" class="quiet" onclick={takeBack}>Choose another way</button>
      {/if}
    {/if}
  </div>
</section>

<style>
  section {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
  }

  /* In every state, and also while scrolling. */
  .head {
    position: var(--go-position);
    z-index: 2;
    top: 0;
    display: flex;
    gap: var(--space-3);
    align-items: center;
    margin: calc(-1 * var(--space-3)) calc(-1 * var(--gutter)) 0;
    padding: var(--space-2) var(--gutter);
    border-bottom: 1px solid var(--hairline);
    background: var(--canvas);
  }

  /* Here, the panel scrolls, and its padding counts. */
  @media (width >= 60rem) and (height > 30rem) {
    .head {
      top: calc(-1 * var(--space-3));
    }
  }

  .head p {
    flex: 1;
    color: var(--ink-muted);
    text-align: right;
    text-wrap: balance;
  }

  .back {
    display: flex;
    gap: var(--space-2);
    align-items: center;
  }

  .again svg {
    width: 1.5rem;
  }

  .again {
    display: grid;
    place-items: center;
    width: var(--control-height);
    padding: 0;
  }

  svg {
    width: 1.25rem;
    fill: none;
    stroke: currentColor;
    stroke-width: 1.5;
  }

  .turning {
    animation: turn 1s linear infinite;
  }

  @keyframes turn {
    to {
      rotate: 1turn;
    }
  }

  @media (prefers-reduced-motion: reduce) {
    .turning {
      animation: none;
    }
  }

  .content {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: var(--space-5);
    padding-block: var(--space-5);
  }

  /* An answer takes the place of all that was there, without movement. */
  .fades {
    transition: opacity 180ms var(--ease-out);

    @starting-style {
      opacity: 0;
    }
  }

  .answer {
    display: grid;
    gap: var(--space-2);
  }

  h2 {
    font: var(--text-section);
    font-size: 2rem;
    overflow-wrap: anywhere;
    outline: none;
  }

  /* Right below the bar, which stays in sight. */
  #trip-title {
    scroll-margin-top: 4.25rem;
  }

  h3,
  legend {
    padding: 0;
    font: var(--text-heading-sm);
  }

  p,
  .name {
    overflow-wrap: anywhere;
  }

  .answer p,
  .bar p {
    font: var(--text-meta);
  }

  fieldset {
    display: grid;
    gap: var(--space-3);
    min-width: 0;
    margin: 0;
    padding: 0;
    border: 0;
  }

  legend {
    margin-bottom: var(--space-3);
  }

  label {
    position: relative;
    display: grid;
    gap: var(--space-2);
    margin: 0;
    padding: var(--space-3);
    border-radius: var(--radius);
    box-shadow: inset 0 0 0 1px var(--border);
    font: var(--text-meta);
    cursor: pointer;
  }

  label:has(:checked) {
    box-shadow: inset 0 0 0 2px var(--ink);
  }

  label:has(:focus-visible) {
    outline: 2px solid var(--accent);
    outline-offset: 3px;
  }

  label:has(:checked) .name {
    font-weight: 600;
  }

  input[type="radio"] {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    margin: 0;
    opacity: 0;
    cursor: pointer;
  }

  .row {
    display: flex;
    flex-wrap: wrap;
    gap: 0 var(--space-3);
    justify-content: space-between;
  }

  .whole {
    white-space: nowrap;
  }

  .time {
    margin-left: auto;
    white-space: nowrap;
  }

  .warnings {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: var(--space-3);
  }

  .warnings:not(:has(*)) {
    display: none;
  }

  .where {
    display: grid;
    gap: var(--space-2);
  }

  .where p,
  li .meta-small,
  label .meta-small {
    color: var(--ink-muted);
  }

  .picture {
    display: block;
    margin-inline: calc(-1 * var(--gutter));
    padding: 0;
    border: 0;
    border-block: 1px solid var(--hairline);
    background: none;
    cursor: pointer;
  }

  .picture:focus-visible {
    outline-offset: -4px;
  }

  ol {
    margin: 0;
    padding: 0;
    list-style: none;
  }

  li {
    display: flex;
    gap: var(--space-4);
    padding-block: var(--space-3);
    border-bottom: 1px solid var(--hairline);
    font: var(--text-meta);
  }

  li:last-child {
    border-bottom: 0;
  }

  li b {
    flex: none;
    width: 3.25rem;
  }

  li div {
    display: grid;
    min-width: 0;
  }

  /* As high for each way. */
  .bar {
    position: var(--go-position);
    z-index: 1;
    bottom: 0;
    display: grid;
    gap: var(--space-2);
    margin-inline: calc(-1 * var(--gutter));
    padding: var(--space-3) var(--gutter);
    border-top: 1px solid var(--hairline);
    background: var(--canvas);
  }

  .bar > p:only-child {
    display: grid;
    align-items: center;
    min-height: var(--control-height);
  }

  .open {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-2);
  }

  .open > :global(.control) {
    flex: 1 0 auto;
  }

  .bar [aria-disabled="true"] {
    cursor: progress;
  }
</style>
